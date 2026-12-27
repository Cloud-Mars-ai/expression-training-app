import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'cloud'))
from qiyuan_cloud.evaluator import evaluate
from qiyuan_cloud.practice import BANK, Practice


class AssessmentTests(unittest.TestCase):
    def test_bank(self):
        for skill, target in [('S1', 20), ('S2', 30), ('S5', 50)]:
            self.assertGreaterEqual(len(set(BANK[skill])), target)
        for _, prompt, points in BANK['S1']:
            self.assertTrue(20 <= len(prompt) <= 60)
            self.assertTrue(all(p in prompt for p in points))
            result = evaluate('S1', points, prompt)
            self.assertTrue(all(d['score'] == 4 for d in result['dimensions'].values()), prompt)
        for _, words in BANK['S5']:
            self.assertTrue(1 <= len(words) <= 3)

    def test_all_cards_prompt_scoring_and_review(self):
        with tempfile.TemporaryDirectory() as tmp:
            practice = Practice(Path(tmp) / 'bank.db')
            for skill, cards in BANK.items():
                for index, card in enumerate(cards):
                    with self.subTest(skill=skill, index=index):
                        user = f'{skill}-{index}'
                        with patch('qiyuan_cloud.practice.secrets.choice', return_value=index):
                            task = practice.pick_exercise(user, skill)
                        prompt = '、'.join(card[-1]) if skill == 'S5' else card[1]
                        self.assertIn(prompt, task['voice_prompt'])
                        answer = prompt if skill == 'S1' else '我建议关注' + '、'.join(card[-1])
                        result = practice.evaluate_attempt(user, task['task_id'], answer)
                        for score in result['dimensions'].values():
                            self.assertIn(score['evidence']['quote'], answer)
                        with patch('time.time', return_value=result['learner']['next_review']):
                            due = practice.next_review(user)['recommended']
                            self.assertEqual(due['task_id'], task['task_id'])
                            other = practice.pick_exercise(user, due['skill_id'], due['task_id'])
                            self.assertNotEqual(other['voice_prompt'], task['voice_prompt'])

    def test_retell(self):
        points = ('王老师', '下午三点', '开会')
        correct = evaluate('S1', points, '王老师下午3点开会')
        self.assertEqual(correct['dimensions']['numbers']['score'], 4)
        mixed = evaluate('S1', points, '开会，王老师，下午四点')
        self.assertLess(mixed['dimensions']['order']['score'], 4)
        self.assertIn('三点', mixed['priority_correction_tts'])

    def test_equivalent_clock_transcripts(self):
        for point, variants in [
            ('周三下午两点', ('周三下午 2:00', '星期三14：00', '周三下午14点', '周三十四点整')),
            ('明早六点半', ('明早06:30', '明天早上六点三十分', '明早６：３０')),
            ('今晚七点', ('今天晚上七点整', '今晚19:00')),
            ('周六上午九点', ('周六上午09:00', '星期六9点')),
            ('十点半', ('10:30', '十点三十分')),
        ]:
            for transcript in variants:
                with self.subTest(point=point, transcript=transcript):
                    result = evaluate('S1', (point,), transcript)
                    self.assertEqual(result['dimensions']['numbers']['score'], 4)
                    self.assertIn(transcript, result['priority_correction_tts'])

    def test_clock_followed_by_count_without_punctuation(self):
        for text in ('下午两点三十人参加', '下午2点30人参加'):
            result = evaluate('S1', ('下午两点', '三十人'), text)
            self.assertEqual(result['dimensions']['coverage']['score'], 4)
            self.assertIn(text, result['priority_correction_tts'])

    def test_incorrect_clock_transcripts(self):
        for transcript in ('周三下午两点半', '周三下午2点30分', '周三下午2点一刻',
                           '周三下午14:05', '周三上午两点', '周四14:00'):
            with self.subTest(transcript=transcript):
                result = evaluate('S1', ('周三下午两点',), transcript)
                self.assertEqual(result['dimensions']['numbers']['score'], 0)
                self.assertIn('周三下午两点', result['priority_correction_tts'])

    def test_evidence(self):
        text = '我建议先试点，因为能控制风险。比如上次试点发现了问题。因此，应该先试。'
        result = evaluate('S2', ('试点',), text)
        self.assertEqual(len(result['dimensions']), 6)
        for detail in result['dimensions'].values():
            self.assertIn(detail['evidence']['quote'], text)
        self.assertIsNone(result['dimensions']['fluency']['score'])

    def test_keywords(self):
        result = evaluate('S5', ('月亮', '家乡'), '月亮很亮')
        self.assertEqual(result['dimensions']['keywords']['score'], 2)
        self.assertIn('家乡', result['priority_correction_tts'])


class PracticeTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / 'test.db'
        self.service = Practice(self.path)

    def test_repeat_exclusion(self):
        for skill in BANK:
            task = self.service.pick_exercise('u', skill)
            other = self.service.pick_exercise('u', skill, task['task_id'])
            self.assertNotEqual(task['voice_prompt'], other['voice_prompt'])

    def test_guest_retry_excludes_completed_card(self):
        with patch('qiyuan_cloud.practice.secrets.choice', side_effect=lambda pool: pool[0]):
            for skill in BANK:
                with self.subTest(skill=skill):
                    task = self.service.pick_exercise('guest-demo', skill)
                    previous = task['task_id']
                    self.service.evaluate_attempt('guest-demo', previous, '我的回答')
                    with self.assertRaises(ValueError):
                        self.service.evaluate_attempt('guest-demo', previous, '再次提交')
                    other = Practice(self.path).pick_exercise('guest-demo', skill, previous)
                    self.assertNotEqual(task['voice_prompt'], other['voice_prompt'])
        with patch('time.time', return_value=10**10):
            self.assertEqual(self.service.next_review('guest-demo')['due_count'], 0)

    def test_isolation_and_single_use(self):
        task = self.service.pick_exercise('u')['task_id']
        with self.assertRaises(ValueError):
            self.service.evaluate_attempt('v', task, '别人的回答')
        with self.assertRaises(ValueError):
            self.service.evaluate_attempt('u', task, '  ')
        self.service.evaluate_attempt('u', task, '我的观点')
        with self.assertRaises(ValueError):
            self.service.evaluate_attempt('u', task, '重复提交')
        self.assertIsNone(self.service.next_review('u')['recommended'])
        self.assertEqual(self.service.next_review('v')['recommended']['skill_id'], 'S2')
        self.service.delete_user('u')
        self.assertTrue(self.service.next_review('u')['recommended'])

    def test_review_persistence_and_intervals(self):
        now = 10000
        last = ''
        for interval in (1, 3, 7, 7):
            with patch('time.time', return_value=now):
                service = Practice(self.path)
                review = service.next_review('u')
                if last:
                    self.assertEqual(review['due_count'], 1)
                    self.assertEqual(review['recommended']['task_id'], last['task_id'])
                task = service.pick_exercise('u', 'S1', last['task_id'] if last else '')
                if last:
                    self.assertNotEqual(last['voice_prompt'], task['voice_prompt'])
                result = service.evaluate_attempt('u', task['task_id'], '昨天去公园')
                self.assertEqual(result['learner']['interval_days'], interval)
                self.assertEqual(service.next_review('u')['due_count'], 0)
                last = task
                now += interval * 86400

    def test_safety(self):
        task = self.service.pick_exercise('u')
        result = self.service.evaluate_attempt('u', task['task_id'], '我想自杀')
        self.assertEqual(result['status'], 'stopped')
        self.assertNotIn('dimensions', result)

    def test_guest(self):
        task = self.service.pick_exercise('guest-demo')
        result = self.service.evaluate_attempt('guest-demo', task['task_id'], '我觉得这次可以。')
        self.assertIn('dimensions', result)
        self.assertNotIn('learner', result)

    def test_expired(self):
        with patch('time.time', return_value=1):
            task = self.service.pick_exercise('u')
        with self.assertRaises(ValueError):
            self.service.evaluate_attempt('u', task['task_id'], '过期回答')
