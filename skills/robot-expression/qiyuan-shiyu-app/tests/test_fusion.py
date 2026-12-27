import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch, MagicMock

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'cloud'), str(ROOT / 'robot-skills/structured-one-minute/src')]
from qiyuan_cloud.evaluator import evaluate
from qiyuan_cloud.practice import Practice
from qiyuan_cloud.rubrics import RUBRICS
from qiyuan_cloud.semantic import validate_assessment
from skill.router import choose, check_command, SwitchTraining


class FusionTests(unittest.TestCase):
    def test_semantics_are_not_inferred_from_connectives(self):
        points = ('午休', '口语', '休息', '教室', '分区', '噪声')
        answers = ['我认为午休就是午休，因为午休，比如午休，所以午休。',
                   '把朗读的同学安排到操场，想睡觉的留在原班。两边隔得远，声音传不过来。']
        with patch.dict(os.environ, {'QIYUAN_SEMANTIC_SCORING': '0'}):
            for text in answers:
                result = evaluate('S2', points, text)
                self.assertTrue(all(d['score'] is None for d in result['dimensions'].values()))
                self.assertNotIn('保持这次', result['priority_correction_tts'])
                self.assertIn('语义评价未完成', result['priority_correction_tts'])
                for detail in result['dimensions'].values():
                    e = detail['evidence']
                    self.assertEqual(e['quote'], text[e['start']:e['end']])

    def test_model_response_and_invalid_evidence_fallback(self):
        text = '我建议分开安排。'
        dimensions = {k: {'score': 2, 'quote': text, 'tip': '说明这样安排的理由。'} for k in RUBRICS['S2']}
        payload = {'dimensions': dimensions}
        env = {'QIYUAN_SEMANTIC_SCORING': '1', 'QIYUAN_MODEL_URL': 'http://127.0.0.1:9000/chat',
               'QIYUAN_MODEL_NAME': 'test', 'QIYUAN_MODEL_API_KEY': ''}
        response = MagicMock()
        response.json.return_value = {'choices': [{'message': {'content': json.dumps(payload)}}]}
        with patch.dict(os.environ, env), patch('qiyuan_cloud.semantic.httpx.Client') as client:
            client.return_value.__enter__.return_value.post.return_value = response
            result = evaluate('S2', ('午休',), text, '怎样安排午休场地？')
            self.assertEqual(result['assessment_mode'], 'semantic')
            dimensions['relevance']['quote'] = '这句话不存在'
            response.json.return_value = {'choices': [{'message': {'content': json.dumps(payload)}}]}
            result = evaluate('S2', ('午休',), text)
            self.assertEqual(result['assessment_mode'], 'rules')
            self.assertIsNone(result['dimensions']['relevance']['score'])

    def test_reject_invalid_model_scores(self):
        text = '一次回答。'
        for invalid in (-1, 5, True, '4'):
            dimensions = {k: {'score': invalid, 'quote': text, 'tip': '补充细节。'} for k in RUBRICS['S2']}
            with self.assertRaises(ValueError):
                validate_assessment({'dimensions': dimensions}, 'S2', text)

    def test_router_ambiguity_and_answer_commands(self):
        self.assertEqual(choose('我明天要面试'), 'S3')
        self.assertEqual(choose('我说话没逻辑'), 'S2')
        self.assertIsNone(choose('面试或者即兴都可以'))
        self.assertIsNone(check_command('面试时我会先明确岗位要求。'))
        with self.assertRaises(SwitchTraining) as caught:
            check_command('切换到即兴')
        self.assertEqual(caught.exception.target, 'S5')

    def test_cancel_retry_and_progress_isolation(self):
        with tempfile.TemporaryDirectory() as tmp:
            service = Practice(Path(tmp) / 'data.db')
            task = service.pick_exercise('a', 'S2')
            service.cancel_exercise('b', task['task_id'])
            service.evaluate_attempt('a', task['task_id'], '我建议安排两处场地。')
            again = service.pick_exercise('a', 'S2', card_id=task['card_id'])
            self.assertEqual(again['card_id'], task['card_id'])
            service.cancel_exercise('a', again['task_id'])
            with self.assertRaises(ValueError):
                service.evaluate_attempt('a', again['task_id'], '取消后提交')
            self.assertEqual(len(service.learner_progress('a')['items']), 1)
            self.assertFalse(service.learner_progress('b')['items'])
            service.delete_user('a')
            self.assertFalse(service.learner_progress('a')['items'])
