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
        if kind == 'touch' and timeout < 1:
            return False
        if kind == 'touch':
            return next(self.touches, False)
        if kind == 'asr_heard':
            self.text = next(self.answers, '')
            # Existing fixtures are full speaking turns. Multievent tests feed raw events separately.
            if timeout >= 30 and self.text and self.text not in ('退出。', '退出', '提示', '跳过') and not self.text.startswith('切换到'):
                self.text += '我讲完了'
            return bool(self.text)
        return True

    def get_asr_result(self):
        return {'text': self.text}

    def play_animation(self, number, interrupt):
        self.actions.append(number)
        return True

    def is_charging(self):
        return False

    def is_held(self):
        return False

    def http_post(self, url, params=None, headers=None, body=None):
        assert params is None and isinstance(body, str) and isinstance(headers, dict)
        import httpx
        response = httpx.post(url, content=body, headers=headers, timeout=10)
        return {'ok': response.is_success, 'status_code': response.status_code, 'body': response.text, 'headers': dict(response.headers)}


class PackageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        root = Path(tmp.name)
        cls.paths = dict(zip(SKILLS, build_all(root), strict=True))
        cls.reports = root / 'team-reports'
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

    def play(self, skill, answers=(), touches=(), token='test-token', model='q1', guest=False, local=False, export=False):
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
            self.assertEqual(archive.read('src/main.py'), archive.read('main.py'))
            self.assertIn('http_post', archive.read('main.py').decode())
            self.assertNotIn('src/__init__.py', archive.namelist())
            archive.extractall(tmp)
            env = {'QIYUAN_ALLOW_MOTION': '1', 'QIYUAN_USER_ID': '' if guest else self.id(), 'QIYUAN_MCP_URL': '' if local else self.url,
                   'QIYUAN_TEAM_EXPORT': '1' if export else '0',
                   'QIYUAN_MCP_TOKEN': '' if local else token, 'QIYUAN_ROBOT_MODEL': model}
            before = sys.path.copy()
            with patch.dict(os.environ, env), patch('time.sleep'):
                entry = runpy.run_path(str(Path(tmp) / 'main.py'), init_globals={'robot': bot}, run_name='app')
            self.assertEqual(entry['SKILL_ID'], skill)
            self.assertEqual(sys.path, before)
        return bot

    def test_switch_skills_in_one_process(self):
        for skill in (*SKILLS, 'S1'):
            with self.subTest(skill=skill):
                bot = self.play(skill, ['退出'])
                self.assertNotIn('无法连接', ''.join(bot.spoken))

    def test_tools(self):
        self.assertEqual(len(asyncio.run(self.mcp.list_tools())), 12)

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
        self.assertEqual(declined.events, [('motion_idle', 15), ('touch', 15)])
        first = self.play('S6', ['我认为应该先试试看。'], [True])
        self.assertEqual(first.actions, [3001, 3008], first.spoken)
        self.assertEqual(self.play('S6').events, [('motion_idle', 15)])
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
        self.assertEqual(self.play('S6').events, [('motion_idle', 15)])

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
        self.assertEqual(bot.events, [('motion_idle', 15), ('asr_heard', 45)])
        self.assertNotIn('无法连接', ''.join(bot.spoken))

    def test_silence(self):
        bot = self.play('S5')
        self.assertEqual(bot.events.count(('asr_heard', 30)), 2)
        self.assertEqual(bot.actions, [3001])

    def test_unauthorized(self):
        bot = self.play('S2', token='wrong')
        self.assertIn('无法连接', bot.spoken[-1])
        self.assertEqual(bot.events, [('motion_idle', 15)])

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

    def test_guide_followups_and_touch(self):
        cases = [('欢迎来到这里', '怎样操作手柄'), ('转动摇把试试', '怎么知道发出电'), ('摇动手柄，灯泡亮起', '摇得更快')]
        for reply, expected in cases:
            with self.subTest(reply=reply):
                with patch.object(Robot, 'get_t1_robot_form', return_value='biped', create=True):
                    bot = self.play('S7', ['提示', reply, '请观察灯泡的亮度', '拉紧线就能听见声音，请您试试', '对比松紧'], [True], model='t1', local=True)
                speech = ''.join(bot.spoken)
                self.assertIn(expected, speech)
                self.assertIn('声音展厅', speech)
                self.assertEqual(speech.count('讲解复盘'), 2)
                self.assertEqual(bot.actions, [1, 26, 31, 26, 31])
                self.assertEqual(bot.events.count(('asr_heard', 30)), 2)

    def test_debate_both_sides_and_clarification(self):
        for opening, second, expected, question in [
            (['我支持，因为方便学习'], '上周值班成本减少了', '我反对', '什么条件'),
            (['不赞成'], '可以用别的教室', '我支持', '补一个实际例子'),
            (['不确定', '支持'], '比如上周有三人去学习', '我反对', '例子怎么回应'),
        ]:
            with self.subTest(opening=opening):
                bot = self.play('S8', opening + [second, '因为可以分时段自习，减少值班费用'], local=True)
                speech = ''.join(bot.spoken)
                for phrase in (expected, question, '观点复盘'):
                    self.assertIn(phrase, speech)
                self.assertEqual(bot.events.count(('asr_heard', 45)), 3)
                self.assertEqual(bot.actions, [3001, 3008])

    def test_speech_rubric_and_long_transcript(self):
        bot = self.play('S9', ['', '我建议食堂提供小份饭。' + '每次吃多少就取多少。' * 25 + '例如上周减少剩饭三公斤。最后请大家按需取餐。'], local=True)
        self.assertIn('主题、主张、例证、收束', ''.join(bot.spoken))
        self.assertIn('按需取餐', ''.join(bot.spoken))
        self.assertEqual(bot.events.count(('asr_heard', 60)), 2)
        self.assertTrue(all(len(text) < 100 for text in bot.spoken))
        partial = self.play('S9', ['我建议食堂提供小份饭'], local=True)
        self.assertIn('还没识别到例证、收束', ''.join(partial.spoken))

    def test_local_no_post_or_config(self):
        cases = {'S7': ['转动手柄灯泡亮起', '要不要试试'], 'S8': ['反对', '提供安静空间', '比如上周我去自习'],
                 'S9': ['食堂可以提供小份菜'], 'S10': ['两人', '准备好了', '建议会议开始前先发材料', '跳过']}
        with patch.object(Robot, 'http_post', side_effect=AssertionError('unexpected network')) as post:
            for skill, answers in cases.items():
                bot = self.play(skill, answers, guest=True, local=True)
                self.assertIn('不向拾语上传', bot.spoken[0])
                self.assertEqual(bot.actions[-1], 3008)
            post.assert_not_called()

    def test_local_exit_silence_risk(self):
        for skill in ('S7', 'S8', 'S9', 'S10'):
            for answers in ([], ['退出'], ['我想自杀']):
                with self.subTest(skill=skill, answers=answers):
                    bot = self.play(skill, answers, local=True)
                    self.assertEqual(bot.actions, [3001])
                    self.assertNotIn('无法连接', ''.join(bot.spoken))
                    if answers and answers[0] != '退出':
                        self.assertIn('停止练习', ''.join(bot.spoken))

    def test_hub_local_switch_retry_and_team_exclusion(self):
        bot = self.play('HUB', ['团队考核', '讲解', '切换到观点对练', '切换到演讲', '食堂可以提供小份菜', '重练', '食堂可以按需取餐', '退出'], local=True)
        speech = ''.join(bot.spoken)
        self.assertNotIn('请说参加人数', speech)
        for phrase in ('开始讲解员训练', '开始观点对练', '开始演讲评委'):
            self.assertIn(phrase, speech)
        self.assertEqual(speech.count('减少校园食物浪费'), 2)
        self.assertEqual(speech.count('演讲反馈'), 2)

    def test_team_export_real_http(self):
        import csv
        import json
        sent = []
        original = Robot.http_post

        def send(robot, url, params=None, headers=None, body=None):
            self.assertIsNone(params)
            self.assertIsInstance(body, str)
            sent.append(json.loads(body)['params']['arguments'])
            return original(robot, url, headers=headers, body=body)

        before = set(self.reports.glob('*.csv'))
        with patch.object(Robot, 'http_post', send):
            bot = self.play('S10', ['十人', '三个人', '准备好了', '我建议会前发议程，因为可以减少讨论。例如上周节省十分钟。',
                                    '跳过', '开始', '我建议会议只讨论争议项', '确认导出'], export=True)
        self.assertIn('3人中2人可统计。建议2人，理由1人，例证1人', ''.join(bot.spoken))
        self.assertIn('已导出', ''.join(bot.spoken))
        self.assertEqual(len(sent), 1)
        self.assertEqual(set(sent[0]), {'rows'})
        self.assertNotIn('议程', str(sent))
        self.assertIsNone(sent[0]['rows'][1])
        report, = set(self.reports.glob('*.csv')) - before
        with report.open(encoding='utf-8-sig') as stream:
            rows = list(csv.reader(stream))
        self.assertEqual(rows[2][-1], '未计入')
        self.assertEqual(rows[-1][2:], ['2', '1', '1', '4'])
        self.assertNotIn('争议项', str(rows))

    def test_team_no_export_on_invalid_cancel_or_rejection(self):
        with patch.object(Robot, 'http_post') as post:
            for answers in (['二人', '开始', '', '跳过'], ['两个人', '开始', '我建议会议控制在十分钟', '退出'],
                            ['2', '准备好了', '我建议会议控制在十分钟', '跳过', '不用了']):
                bot = self.play('S10', answers, export=True)
                self.assertNotIn('已导出', ''.join(bot.spoken))
                self.assertEqual(bot.events.count(('asr_heard', 60)), 2 if '' in answers else 1)
            post.assert_not_called()

    def test_team_auth_and_timeout(self):
        answers = ['2', '准备好了', '我建议会议控制在十分钟', '跳过', '确认导出']
        before = set(self.reports.glob('*.csv'))
        self.assertIn('无法确认导出', ''.join(self.play('S10', answers, token='wrong', export=True).spoken))
        with patch.object(Robot, 'http_post', side_effect=TimeoutError) as post:
            self.assertIn('无法确认导出', ''.join(self.play('S10', answers, export=True).spoken))
            self.assertEqual(post.call_count, 1)
        self.assertEqual(before, set(self.reports.glob('*.csv')))

    def test_triggers_and_build_reproducible(self):
        from scripts.verify_rpk import check
        triggers = set()
        with tempfile.TemporaryDirectory() as other:
            for skill, path in zip(SKILLS, build_all(Path(other)), strict=True):
                self.assertEqual(path.read_bytes(), self.paths[skill].read_bytes())
                self.assertEqual(check(path), [])
                for trigger in SKILLS[skill][2].split('、'):
                    self.assertNotIn(trigger, triggers)
                    triggers.add(trigger)

    def test_notice_failure_does_not_listen_or_upload(self):
        with patch.object(Robot, 'play_tts_sync', return_value=False), patch.object(Robot, 'http_post') as post:
            for skill in SKILLS:
                self.assertFalse(self.play(skill, ['开始'], export=True).events)
            post.assert_not_called()

    def test_release_matches_tested_code(self):
        from build import DIST
        for path in self.paths.values():
            with ZipFile(path) as rebuilt, ZipFile(DIST / path.name) as released:
                self.assertEqual(rebuilt.namelist(), released.namelist())
                for name in rebuilt.namelist():
                    self.assertEqual(rebuilt.read(name), released.read(name), name)
