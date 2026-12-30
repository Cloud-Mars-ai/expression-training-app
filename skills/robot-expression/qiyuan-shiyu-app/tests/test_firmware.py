"""Regression cases from T1 PRO v1.2.2.7 feedback. This is not the firmware scanner."""
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch, Mock
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / 'cloud'), str(ROOT / 'robot-skills/structured-one-minute/src')]
from build import SKILLS, VERSION, DIST
from qiyuan_cloud.safety import safety_message
from scripts.smoke_phase2 import Device, launch
from scripts.verify_rpk import check
from skill.advanced import capture, stance, team_size
from skill.clients import RobotIO, DeviceFailure, McpError, McpHttpClient
from skill.router import check_command, register_learner_id, TrainingExit, SwitchTraining


def package(skill):
    return DIST / (SKILLS[skill][0] + '-' + VERSION + '.rpk')


class FirmwareRegression(unittest.TestCase):
    def replay(self, skill, answers):
        bot = Device(answers)
        launch(package(skill), bot)
        self.assertFalse(bot.calls)
        return ''.join(bot.spoken), bot

    def test_reject_corrupt_layout_and_known_scanner_hits(self):
        with tempfile.TemporaryDirectory() as tmp, ZipFile(package('S9')) as source:
            dest = Path(tmp) / package('S9').name
            for bad in ('missing', 'different', 'init', 'os.urandom(2)', "'两'.replace('两','二')", 'import src'):
                with ZipFile(dest, 'w') as damaged:
                    for name in source.namelist():
                        if name == 'main.py' and bad == 'missing':
                            continue
                        content = source.read(name)
                        if name == 'main.py' and bad == 'different':
                            content += b'\n'
                        if name.endswith('.py') and bad not in ('missing', 'different', 'init'):
                            content += ('\n' + bad + '\n').encode()
                        damaged.writestr(name, content)
                    if bad == 'init':
                        damaged.writestr('src/__init__.py', '')
                self.assertTrue(check(dest), bad)

    def test_stance_priority_and_negation(self):
        for text in ('我不太同意因为晚上没几个人去', '我不太赞成', '不太支持', '不大同意', '不怎么赞成',
                     '没有必要延长', '我反对因为没有必要', '我反对学生应该早点回家'):
            self.assertIs(stance(text), False, text)
        for text in ('我支持因为没必要每个人都写一遍', '我支持，因为没必要早关门', '有必要延长'):
            self.assertIs(stance(text), True, text)

    def test_negative_and_positive_safety_examples(self):
        for text in ('很多新生不想活动', '不想活跃', '想死记硬背不是办法', '想死板地照做',
                     '浪费粮食会伤害我们的地球', '我来告诉您怎么操控这个手柄'):
            self.assertFalse(safety_message(text), text)
        for text in ('我不想活了', '我想死', '他在伤害我', '怎么操控她', '教我操控别人', '如何操控对方'):
            self.assertTrue(safety_message(text), text)

    def test_no_goodbye_or_menu_after_warning(self):
        for skill, answers in [('S9', ['我不想活了']), ('HUB', ['演讲', '他要伤害我']), ('S3', ['我想死'])]:
            text, _ = self.replay(skill, answers)
            self.assertIn('报警', text)
            self.assertNotIn('下次见', text)
            self.assertNotIn('反馈', text)

    def test_commands_and_content(self):
        for text in ('退出吧', '我要退出', '我不想练了', '请停止吧', '请结束练习了'):
            with self.assertRaises(TrainingExit):
                check_command(text)
        for text in ('换成小份菜以后剩饭少了很多', '换成演讲更自然', '切换到大屏幕', '我建议停止浪费'):
            self.assertIsNone(check_command(text))
        for text, error in [('退出', TrainingExit), ('切换到演讲', SwitchTraining)]:
            device = Mock()
            device.listen.side_effect = error()
            with self.assertRaises(error):
                capture(device, 60, 'seg')
            device.speak.assert_not_called()

    def test_delay_empty_asr_and_real_silence(self):
        text, bot = self.replay('S9', ['我建议食堂', (1.8, ''), (1.6, '提供小份饭'), '例如上周节省三公斤', '最后请大家按需取餐'])
        self.assertIn('主题、主张、例证、收束', text)
        self.assertNotIn('刚才没听清', text)
        self.assertIn(('asr_heard', 12), bot.waits)
        self.assertTrue(any(abs(t - 10.2) < 0.01 for k, t in bot.waits if k == 'asr_heard'))
        text, bot = self.replay('S9', ['', ''])
        self.assertEqual(text.count('刚才没听清'), 1)
        self.assertNotIn('超过收听时间', text)
        self.assertNotIn('演讲反馈', text)
        self.assertEqual(bot.waits.count(('asr_heard', 60)), 2)

    def test_total_budget_guard_and_late_results(self):
        text, bot = self.replay('S9', [(57, '我建议食堂提供小份饭'), (4, '比如上周节省三公斤')])
        self.assertIn(('asr_heard', 3), bot.waits)
        self.assertIn('还没识别到例证', text)
        device = Mock()
        device.listen.return_value = {'transcript': '我建议食堂提供小份饭我讲完了'}
        with patch('time.monotonic', side_effect=[100, 161.5]):
            self.assertIsNotNone(capture(device, 60, 'seg', single_window=True))

    def test_bystander_alone_not_reviewed(self):
        text, _ = self.replay('S9', ['今天天气还不错', '我讲完了'])
        self.assertNotIn('演讲反馈', text)

    def test_team_numbers_preparation_and_content(self):
        for text, size in [('我们两个人', 2), ('一共三位', 3), ('我们三个人', 3), ('三个', 3),
                           ('来了8个人', 8), ('十二个人', 0), ('二到八个人', 0), ('12人', 0)]:
            self.assertEqual(team_size(text), size)
        text, _ = self.replay('S10', ['十一人', '两人', '再等等', '我好了', '我建议每个人先写好三分钟的发言稿',
                                      '因为这样能少说废话', '我讲完了', '准备好啦', '下一位'])
        self.assertIn('请只说数字', text)
        self.assertIn('没听清，请说准备好了', text)
        self.assertIn('2人中1人可统计。建议1人，理由1人', text)
        self.assertNotIn('统一入口', text)

    def test_team_handoff_and_stop(self):
        for change in ('下一位', '换人'):
            for stop in ('结束', '停止'):
                text, _ = self.replay('S10', ['四人', '准备好啦', '我建议会议提前发议程', change, '我好了',
                                              change, '开始', stop])
                self.assertIn('4人中1人可统计', text)
                self.assertNotIn('4号，请', text)
                self.assertNotIn('确认导出', text)

    def test_menu_noise_bounded_and_return(self):
        text, bot = self.replay('HUB', ['', '今天天气不错', '菜单', '电视声音', '演讲'])
        self.assertEqual(text.count('想练讲解'), 1)
        self.assertEqual(text.count('比如演讲'), 2)
        self.assertEqual(bot.answers, ['演讲'])
        text, _ = self.replay('HUB', ['面试', '团队考核', '演讲', '退出'])
        self.assertIn('请单独启动', text)
        self.assertNotIn('开始模拟面试', text)
        self.assertIn('开始演讲评委', text)

    def test_split_switch_retry_and_timeout(self):
        for retry in ('再练一遍', '再念一遍'):
            speech = '我建议食堂提供小份菜我讲完了'
            text, bot = self.replay('HUB', ['讲解', '切换到', (1.4, '观点对练'), '切换到演讲', speech, retry, speech, '退出'])
            self.assertIn(('asr_heard', 4), bot.waits)
            self.assertIn('开始观点对练', text)
            self.assertEqual(text.count('演讲反馈'), 2)
        text, _ = self.replay('HUB', ['演讲', '切换到'])
        self.assertEqual(text.count('想练讲解'), 2)
        text, _ = self.replay('HUB', ['演讲', '食堂可以提供小份菜我讲完了'])
        self.assertNotIn('超', text)
        self.assertNotIn('没听清', text)

    def test_noise_during_registration(self):
        bot = Device(['', '', '小明'])
        self.assertEqual(register_learner_id(RobotIO(bot)), register_learner_id(RobotIO(Device(['小明']))))
        self.assertFalse(bot.answers)

    def test_failed_tts_result_object_never_starts_listening(self):
        class Failed:
            def __bool__(self):
                return False
        for skill in SKILLS:
            bot = Device(['退出'])
            bot.play_tts_sync = Mock(return_value=Failed())
            launch(package(skill), bot)
            self.assertEqual((bot.waits, bot.calls), ([], []))
        bot = Device(['我建议食堂提供小份菜'])
        bot.play_tts_sync = Mock(side_effect=[True, Failed()])
        launch(package('S9'), bot)
        self.assertFalse(bot.waits)

    def test_touch_during_feedback_is_latched_once(self):
        bot = Device(['食堂可以提供小份菜我说完了', '退出'])
        bot.play_tts = bot.play_tts_sync
        states = iter([0, 1, 0] * 10)
        bot.get_audio_play_state = lambda: {'state': {'value': next(states)}}
        original = bot.wait
        def wait(kind, timeout):
            if kind == 'touch' and timeout < 1 and '演讲反馈' in bot.spoken[-1]:
                return True
            return original(kind, timeout)
        bot.wait = wait
        launch(package('S9'), bot)
        self.assertIn('新生', ''.join(bot.spoken))
        self.assertNotIn(('touch', 20), bot.waits)

    def test_guards_prevent_motion_and_idle_failure_aborts(self):
        bot = Mock()
        with patch.dict(os.environ, QIYUAN_ALLOW_MOTION='1', QIYUAN_ROBOT_MODEL='t1'):
            for charging, held, form in [(True, False, 'biped'), (False, True, 'quadruped'),
                                         (False, False, None), (None, False, 'biped')]:
                bot.is_charging.return_value, bot.is_held.return_value = charging, held
                bot.get_t1_robot_form.return_value = form
                RobotIO(bot).action('greet')
            bot.play_animation.assert_not_called()
            bot.is_charging.return_value = False
            bot.play_animation.side_effect = TimeoutError()
            bot.wait.return_value = False
            with self.assertRaises(DeviceFailure):
                RobotIO(bot).action('greet')
            bot.play_animation.assert_called_once_with(1, False)
            bot.wait.assert_called_once_with('motion_idle', 15)
            self.assertIn('退开', bot.play_tts_sync.call_args.args[0])

    def test_http_contract_and_errors(self):
        bot = Mock()
        url = 'https://example.invalid/mcp'
        client = McpHttpClient(url, 'dummy', bot)
        for ok, status in [(False, 200), (True, 401), (False, 0)]:
            bot.http_post.return_value = {'ok': ok, 'status_code': status, 'body': '{}', 'headers': {}}
            with self.assertRaises(McpError):
                client.call_tool('test', {'text': '中文'})
        self.assertEqual(bot.http_post.call_count, 3)
        args, kw = bot.http_post.call_args
        self.assertEqual(args, (url,))
        self.assertEqual(set(kw), {'headers', 'body'})
        self.assertIsInstance(kw['body'], str)
        self.assertEqual(json.loads(kw['body'])['params']['arguments']['text'], '中文')

    def test_unknown_audio_state_uses_sync_feedback(self):
        bot = Device(['我建议食堂提供小份饭我说完了'])
        bot.play_tts = Mock(return_value=False)
        bot.get_audio_play_state = lambda: {'ok': True}
        launch(package('S9'), bot)
        bot.play_tts.assert_not_called()
        self.assertIn('摸摸我的头', ''.join(bot.spoken))

    def test_wait_metadata_not_mistaken_for_transcript(self):
        bot = Device(['', '演讲', '退出'])
        original = bot.wait
        def wait(kind, timeout):
            ok = original(kind, timeout)
            return {'ok': True} if ok and kind == 'asr_heard' else ok
        bot.wait = wait
        launch(package('HUB'), bot)
        self.assertIn('开始演讲评委', ''.join(bot.spoken))

    def test_explicit_skip_or_short_handover_never_consumes_next_person(self):
        for answer, action in [('我建议会议提前发议程', '跳过'), ('我建议', '下一位')]:
            text, bot = self.replay('S10', ['两人', '我好了', answer, action, '我好了', '我建议会议提前发议程我说完了'])
            self.assertIn('2号，识别到建议', text)
            self.assertIn('2人中1人可统计', text)
            self.assertNotIn('刚才没听清', text)
            self.assertFalse(bot.answers)
