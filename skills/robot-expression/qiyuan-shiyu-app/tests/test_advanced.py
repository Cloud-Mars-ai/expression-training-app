import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'cloud'), str(ROOT / 'robot-skills/structured-one-minute/src')]
from qiyuan_cloud.team import TeamReports
from skill.advanced import (DEBATES, EXHIBITS, SPEECHES, TEAM_CARD, EndRound, capture,
                            evidence, speech, stance, team_row, team_size)
from skill.clients import McpError, McpHttpClient, RobotIO, _runtime_setting
from skill.router import choose


def segment(text, elapsed=1250):
    return {'id': 'team-01-2', 'start_ms': 120, 'end_ms': 120 + elapsed, 'text': text}


class LocalPracticeTests(unittest.TestCase):
    def test_unique_cards_and_router(self):
        cards = (*DEBATES, *EXHIBITS, *SPEECHES, TEAM_CARD)
        self.assertEqual(len({card[0] for card in cards}), 7)
        for text, expected in [('讲解员', 'S7'), ('辩论', 'S8'), ('演讲评委', 'S9'),
                               ('讲解还是演讲', None), ('团队考核', None), ('S10', None)]:
            self.assertEqual(choose(text), expected)

    def test_evidence_matches_real_window_and_text(self):
        robot = Mock()
        robot.listen.return_value = {'transcript': '我建议把会议改成十分钟。我讲完了'}
        with patch('skill.advanced.time.monotonic', side_effect=[1.5, 3.75]):
            answer = capture(robot, 60, 'team-01-2')
        hit = evidence([answer], '十分钟')
        self.assertEqual(hit['segment_id'], 'team-01-2')
        self.assertEqual((hit['start_ms'], hit['end_ms']), (1500, 3750))
        self.assertEqual(hit['quote'], answer['text'][hit['offset']:hit['offset'] + len(hit['quote'])])

    def test_late_and_failed_asr_not_scored(self):
        robot = Mock()
        robot.listen.return_value = {'transcript': '建议开会先发议程我讲完了'}
        with patch('skill.advanced.time.monotonic', side_effect=[1, 64]):
            self.assertIsNone(capture(robot, 60, 'team-01-1', single_window=True))
        robot.listen.side_effect = RuntimeError('SDK error')
        with self.assertRaises(EndRound):
            capture(robot, 60, 'team-01-1')

    def test_stance_and_paraphrases(self):
        for text in ('不支持', '不赞成', '不同意', '不应该', '我反对'):
            self.assertIs(stance(text), False)
        for text in ('赞成', '我同意', '我支持'):
            self.assertIs(stance(text), True)
        for text in ('我不反对', '赞成也反对', '不确定', '不错'):
            self.assertIsNone(stance(text))
        self.assertTrue(evidence([segment('旋转摇把，小灯就亮了')], EXHIBITS[0][2]))
        self.assertTrue(evidence([segment('把线绷直，对面能听见')], EXHIBITS[1][3]))

    def test_generic_speech_and_misplaced_closing(self):
        for text in ('我建议大家重视这件事情。', '总之这很好，学校食堂有很多不同的饭菜可供挑选。'):
            robot = Mock()
            robot.listen.return_value = {'transcript': text + '我讲完了'}
            self.assertTrue(speech(robot, SPEECHES[0]))
            tip = robot.speak.call_args.args[0]
            self.assertIn('还没识别到', tip)
            self.assertIn('收束', tip)

    def test_roster_and_unscorable(self):
        for text, n in [('2', 2), ('两个人', 2), ('共八人', 8), ('12', 0), ('一人', 0), ('三或四人', 0)]:
            self.assertEqual(team_size(text), n)
        for text in ('', '会议', '因为会议所以会议比如会议', '例如图书馆有十个人', '这是今天的会议主题'):
            self.assertIsNone(team_row(segment(text)))
        text = '我建议开会前先发材料，因为大家能先阅读，例如上周节省了十分钟'
        self.assertIsNone(team_row(segment(text, 62001)))
        self.assertEqual(team_row(segment(text)), {'window_ms': 1250, 'proposal': 1, 'reason': 1, 'example': 1})

    def test_export_disabled_and_strict_shape(self):
        with tempfile.TemporaryDirectory() as tmp:
            reports = TeamReports(Path(tmp))
            row = dict(window_ms=123, proposal=1, reason=0, example=0)
            with patch.dict(os.environ, QIYUAN_TEAM_EXPORT='0'):
                self.assertEqual(reports.export_team([row, None])['status'], 'disabled')
            with patch.dict(os.environ, QIYUAN_TEAM_EXPORT='1'):
                for bad in ([None, None], [row], [row] * 9, [dict(row, name='private'), None],
                            [dict(row, reason=True), row], [dict(row, window_ms=-1), None],
                            [dict(row, example=2), row], [dict(row, proposal=0), row]):
                    self.assertEqual(reports.export_team(bad)['status'], 'invalid')
            self.assertEqual(list(Path(tmp).iterdir()), [])

    def test_remote_requires_https_and_token(self):
        robot = Mock()
        for url, token in [('http://demo.invalid/mcp', 'abc'), ('https://demo.invalid/mcp', ''), ('', '')]:
            with self.assertRaises(McpError):
                McpHttpClient(url, token, robot).call_tool('export_team', {})
        robot.http_post.assert_not_called()

    def test_config_and_animation_fallback(self):
        class Device:
            def get_config(self, name):
                return {'QIYUAN_ROBOT_MODEL': 't1'}.get(name)

            def play_action(self, name):
                raise RuntimeError('unsupported')

        device = Device()
        with patch.dict(os.environ, QIYUAN_ROBOT_MODEL=''):
            self.assertEqual(_runtime_setting(device, 'QIYUAN_ROBOT_MODEL'), '')
            self.assertEqual(RobotIO(device)._animation_candidates('cheer'), [])
            RobotIO(device).action('cheer')
