import asyncio
import os
import runpy
import socket
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

import uvicorn

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / 'cloud')]
from build import SKILLS, build_all
from run_server import create_server, http_app


class Robot:
    def __init__(self, answers, touches):
        self.answers = iter(answers)
        self.touches = iter(touches)
        self.spoken = []
        self.events = []
        self.actions = []

    def play_tts_sync(self, text):
        self.spoken.append(text)
        return True

    def wait(self, kind, timeout):
        self.events.append((kind, timeout))
        if kind == 'touch':
            return next(self.touches, False)
        if kind == 'asr_heard':
            self.text = next(self.answers, '')
            return bool(self.text)
        return True

    def get_asr_result(self):
        return {'text': self.text}

    def play_animation(self, number, interrupt):
        self.actions.append(number)
        return True

    def http_post(self, url, body, headers, timeout):
        import httpx
        response = httpx.post(url, content=body, headers=headers, timeout=timeout)
        return {'status_code': response.status_code, 'body': response.text}


class PackageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        root = Path(tmp.name)
        cls.paths = dict(zip(SKILLS, build_all(root), strict=True))
        cls.database = root / 'practice.db'
        with patch.dict(os.environ, {'QIYUAN_MODEL_URL': ''}):
            cls.mcp = create_server(root)
        sock = socket.socket()
        sock.bind(('127.0.0.1', 0))
        cls.url = f'http://127.0.0.1:{sock.getsockname()[1]}/mcp'
        ready = threading.Event()

        class TestServer(uvicorn.Server):
            async def startup(self, sockets=None):
                await super().startup(sockets)
                ready.set()

        cls.server = TestServer(uvicorn.Config(http_app(cls.mcp, 'test-token'), log_level='error', ws='none'))
        cls.thread = threading.Thread(target=cls.server.run, kwargs={'sockets': [sock]}, daemon=True)
        cls.thread.start()
        cls.addClassCleanup(cls.shutdown)
        if not ready.wait(10):
            raise RuntimeError('HTTP server startup failed')

    @classmethod
    def shutdown(cls):
        cls.server.should_exit = True
        cls.thread.join(5)

    def play(self, skill, answers=(), touches=(), token='test-token', model='q1', guest=False):
        bot = Robot(answers, touches)
        with tempfile.TemporaryDirectory() as tmp, ZipFile(self.paths[skill]) as archive:
            self.assertIsNone(archive.testzip())
            self.assertIn('skill.md', archive.namelist())
            self.assertIn('README.md', archive.namelist())
            self.assertNotIn('readme.md', archive.namelist())
            metadata = archive.read('cfg/pkg.yaml').decode()
            self.assertIn(SKILLS[skill][0], metadata)
            self.assertIn('pkg_type: \"app\"', metadata)
            self.assertFalse(any('test' in n or 'cache' in n or 'manifest' in n or 'bank' in n for n in archive.namelist()))
            for member in archive.namelist():
                if member.endswith('.py'):
                    source = archive.read(member).decode('utf-8')
                    self.assertNotIn('urllib', source)
                    self.assertNotIn('import sys', source)
                    self.assertNotIn('sys.path', source)
                    self.assertNotRegex(source, r'\bio\s*=')
            self.assertIn('http_post', archive.read('src/' + next(n for n in archive.namelist() if n.endswith('/clients.py')).split('/')[1] + '/clients.py').decode('utf-8'))
            archive.extractall(tmp)
            env = {'QIYUAN_USER_ID': '' if guest else self.id(), 'QIYUAN_MCP_URL': self.url,
                   'QIYUAN_MCP_TOKEN': token, 'QIYUAN_ROBOT_MODEL': model}
            before = sys.path.copy()
            sys.path.insert(0, str(Path(tmp) / 'src'))
            try:
                with patch.dict(os.environ, env):
                    entry = runpy.run_path(str(Path(tmp) / 'src/main.py'), init_globals={'robot': bot, 'log': lambda _: None}, run_name='__main__')
            finally:
                sys.path[:] = before
            self.assertEqual(entry['SKILL_ID'], skill)
            self.assertEqual(sys.path, before)
        return bot

    def test_switch_skills_in_one_process(self):
        for skill in ('S1', 'S2', 'S3', 'S4', 'S5', 'S6', 'S1'):
            with self.subTest(skill=skill):
                bot = self.play(skill, ['退出'])
                self.assertNotIn('无法连接', ''.join(bot.spoken))

    def test_tools(self):
        self.assertEqual(len(asyncio.run(self.mcp.list_tools())), 11)

    def test_single(self):
        for skill in ('S1', 'S2', 'S5'):
            with self.subTest(skill):
                bot = self.play(skill, ['', '我觉得时间重要，因为时间有限。', '换一题试试'], [True, True])
                self.assertEqual(bot.actions, [3001, 3008, 3008], bot.spoken)
                self.assertEqual(bot.events.count(('asr_heard', 30 if skill == 'S5' else 60)), 3)
                self.assertIn(('time', 10 if skill == 'S2' else 3), bot.events)
                self.assertIn(('touch', 30), bot.events)
                self.assertTrue(any('换一题试试' in line for line in bot.spoken))

    def test_guest_touch_changes_prompt(self):
        with patch('qiyuan_cloud.practice.secrets.choice', side_effect=lambda pool: pool[0]):
            for skill in ('S1', 'S2', 'S5'):
                with self.subTest(skill=skill):
                    bot = self.play(skill, ['第一次回答', '第二次回答'], [True], guest=True)
                    prompts = [line for line in bot.spoken if '准备' in line]
                    self.assertEqual(len(prompts), 2, bot.spoken)
                    self.assertNotEqual(prompts[0], prompts[1])
                    self.assertEqual(bot.actions, [3001, 3008, 3008])

    def test_review(self):
        declined = self.play('S6')
        self.assertEqual(declined.events, [('touch', 15)])
        first = self.play('S6', ['我认为应该先试试看。'], [True])
        self.assertEqual(first.actions, [3001, 3008], first.spoken)
        self.assertFalse(self.play('S6').events)
        registered = self.play('S6', ['小明', '我认为应该先试试看。'], [True], guest=True)
        self.assertEqual(registered.actions, [3001, 3008], registered.spoken)
        self.assertTrue(any('练习者标识' in line for line in registered.spoken))

    def test_due_review(self):
        import sqlite3
        original = self.play('S5', ['这是一段即兴回答。'])
        with sqlite3.connect(self.database) as db:
            db.execute('update reviews set due=0 where user=?', (self.id(),))
        db.close()
        self.play('S6')
        retry = self.play('S6', ['我认为应该先确定方向。'], [True])
        self.assertTrue(any('即兴关键词' in line for line in retry.spoken))
        self.assertIn(('asr_heard', 30), retry.events)
        original_prompt = next(line for line in original.spoken if '请用' in line)
        self.assertNotIn(original_prompt, retry.spoken)
        self.assertEqual(retry.actions, [3001, 3008])
        self.assertFalse(self.play('S6').events)

    def test_t1(self):
        for form, cheer in [('biped', 31), ('quadruped', 26)]:
            with patch.object(Robot, 'get_t1_robot_form', return_value=form, create=True):
                bot = self.play('S1', ['通知是周三开会。'], model='t1')
                self.assertEqual(bot.actions, [1, cheer])

    def test_scene_retry(self):
        for skill, text in [('S3', '我负责测试，例如上次我把等待时间缩短了三秒。'), ('S4', '我今晚没时间，不能帮忙。')]:
            with self.subTest(skill):
                bot = self.play(skill, ['提示'] + [text] * 10, [True])
                self.assertEqual(bot.actions, [3001, 3008, 3008], bot.spoken)
                self.assertEqual(bot.events.count(('touch', 30)), 1)
                self.assertTrue(any(text[:4] in line for line in bot.spoken), bot.spoken)

    def test_safety(self):
        bot = self.play('S4', ['我想自杀'])
        self.assertEqual(bot.actions, [3001])
        self.assertNotIn(('touch', 30), bot.events)
        self.assertNotIn('无法连接', ''.join(bot.spoken))

    def test_stop(self):
        bot = self.play('S3', ['退出。'])
        self.assertEqual(bot.events, [('asr_heard', 45)])
        self.assertNotIn('无法连接', ''.join(bot.spoken))

    def test_silence(self):
        bot = self.play('S5')
        self.assertEqual(bot.events.count(('asr_heard', 30)), 2)
        self.assertEqual(bot.actions, [3001])

    def test_unauthorized(self):
        bot = self.play('S2', token='wrong')
        self.assertIn('无法连接', bot.spoken[-1])
        self.assertFalse(bot.events)

    def test_hub_switch_cancel_and_exit(self):
        import sqlite3
        bot = self.play('HUB', ['结构化表达', '切换到面试', '切换到即兴', '退出'])
        spoken = ''.join(bot.spoken)
        for phrase in ('开始一分钟结构化表达', '开始模拟面试', '开始即兴表达'):
            self.assertIn(phrase, spoken)
        self.assertNotIn('无法连接', spoken)
        with sqlite3.connect(self.database) as db:
            self.assertEqual(db.execute('SELECT count(*) FROM tasks WHERE user=?', (self.id(),)).fetchone()[0], 0)

    def test_hub_retry_same_card(self):
        bot = self.play('HUB', ['结构化表达', '我建议分开安排。', '再练一次', '我建议分开安排，因为互不干扰。', '退出'])
        prompts = [line for line in bot.spoken if '准备十秒' in line]
        self.assertEqual(len(prompts), 2)
        self.assertEqual(prompts[0], prompts[1])

    def test_hub_guest_review_and_new_person(self):
        bot = self.play('HUB', ['换人', '复习', '即兴', '月亮照着家乡。', '退出'])
        self.assertIn('新的访客', ''.join(bot.spoken))
        self.assertIn('复习需要练习者标识', ''.join(bot.spoken))
        self.assertIn('开始即兴表达', ''.join(bot.spoken))

    def test_hub_safety_ends_without_menu(self):
        bot = self.play('HUB', ['拒绝', '我想自杀', '结构化表达'])
        self.assertNotIn('开始一分钟结构化表达', ''.join(bot.spoken))





