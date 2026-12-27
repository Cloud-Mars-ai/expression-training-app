import sys
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "cloud"))
from qiyuan_cloud.scenes import SceneService, safety_message


class SceneTests(unittest.TestCase):
    def setUp(self):
        timer = patch("qiyuan_cloud.scenes.Timer")
        self.timer = timer.start()
        self.addCleanup(timer.stop)
        self.service = SceneService()

    def call(self, name, sid, **args):
        return self.service.call(name, {"user_id": "甲", "session_id": sid, **args})

    def start(self, skill="S3"):
        return self.service.call("start_scene", {"user_id": "甲", "skill_id": skill})

    def turn(self, sid, text):
        return self.call("role_turn", sid, transcript=text)

    def test_all_topics_and_round_limits(self):
        for skill, rounds in (("S3", 4), ("S4", 5)):
            topics = set()
            for _ in range(10):
                scene = self.start(skill)
                sid = scene["session_id"]
                topics.add(scene["tts"])
                for n in range(1, rounds + 1):
                    self.assertTrue(self.call("get_hint", sid)["tts"])
                    reply = self.turn(sid, "我想想")
                    self.assertTrue(reply["tts"])
                    self.assertEqual(reply["status"], "active" if n < rounds else "finished")
                with self.assertRaises(ValueError):
                    self.turn(sid, "继续")
            self.assertEqual(len(topics), 10)

    def test_interview_follows_answer_and_adjusts_pressure(self):
        a, b, c = (self.start()["session_id"] for _ in range(3))
        self.assertIn("亲自", self.turn(a, "我们一起解决了问题")["tts"])
        self.assertIn("为什么", self.turn(b, "我负责改造页面")["tts"])
        self.assertIn("别着急", self.turn(c, "我很紧张，不知道怎么说")["tts"])
        self.assertIn("证据", self.turn(a, "我先排查了日志")["tts"])
        self.assertIn("结果", self.turn(b, "耗时减少了30%")["tts"])
        self.assertIn("时间减半", self.turn(a, "请加大压力")["tts"])
        self.assertIn("补救", self.turn(b, "这次没达到目标")["tts"])

    def test_boundary_respected_through_closing(self):
        for n in range(1, 6):
            sid = self.start("S4")["session_id"]
            for _ in range(n - 1):
                self.assertEqual(self.turn(sid, "我再考虑看看")["status"], "active")
            refusal = " 不好意思，今天我不能答应。 "
            reply = self.turn(sid, refusal)
            self.assertIn("尊重", reply["tts"])
            for _ in range(n, 3):
                self.assertEqual(reply["status"], "active")
                self.assertNotIn("？", reply["tts"])
                reply = self.turn(sid, "谢谢理解")
            self.assertEqual(reply["status"], "finished")
            self.assertIn(refusal, self.call("coach_review", sid)["tts"])

    def test_boundary_distinguishes_hesitation_from_refusal(self):
        sid = self.start("S4")["session_id"]
        self.assertIn("不用着急", self.turn(sid, "我不知道怎么拒绝")["tts"])
        self.assertIn("尊重", self.turn(sid, "对不起，我这次实在做不了")["tts"])
        self.turn(sid, "谢谢")
        self.assertIn("做不了", self.call("coach_review", sid)["tts"])

    def test_verbatim_review_and_single_retry(self):
        cases = {
            "S3": ["  嗯，嗯……  我负责 A 组。 ", "反馈不错。", "好的", "谢谢！"],
            "S4": ["  不行。 ", "谢谢理解", "再见"],
        }
        for skill, answers in cases.items():
            scene = self.start(skill)
            sid = scene["session_id"]
            for text in answers:
                self.turn(sid, text)
            review = self.call("coach_review", sid)
            self.assertEqual(review["evidence"], answers)
            self.assertIn(answers[0], review["tts"])
            self.assertTrue(review["priority_correction"])
            review["evidence"].clear()
            self.assertEqual(self.call("coach_review", sid)["evidence"], answers)
            retry = self.call("retry_scene", sid)
            other = retry["session_id"]
            self.assertNotEqual(other, sid)
            self.assertEqual(retry["tts"], scene["tts"])
            with self.assertRaises(ValueError):
                self.call("retry_scene", sid)
            for _ in range(4 if skill == "S3" else 5):
                self.turn(other, "新的回答")
            self.assertEqual(set(self.call("coach_review", other)["evidence"]), {"新的回答"})
            with self.assertRaises(ValueError):
                self.call("retry_scene", other)

    def test_safety_stops_both_scenes(self):
        for text in ("我并不想死", "压力有点大", "我想结束练习", "今晚不替班"):
            self.assertEqual(safety_message(text), "")
        for text in ("我想自 杀", "不想活了", "我正在被家暴", "他威胁我", "我想伤害他", "我想自伤"):
            self.assertTrue(safety_message(text), text)
        for skill in ("S3", "S4"):
            sid = self.start(skill)["session_id"]
            self.turn(sid, "先想想")
            text = "我不想活了"
            self.assertEqual(self.turn(sid, text), {"status": "stopped", "tts": safety_message(text)})
            for tool in ("role_turn", "coach_review", "get_hint", "retry_scene"):
                with self.assertRaises(ValueError):
                    self.call(tool, sid, transcript="继续")
            self.call("end_scene", sid)

    def test_owner_validation_and_release(self):
        sid = self.start()["session_id"]
        for tool in ("role_turn", "get_hint", "end_scene"):
            with self.assertRaises(ValueError):
                self.call(tool, sid, user_id="乙", transcript="回答")
        for value in (None, "  ", [], 42):
            with self.assertRaises(ValueError):
                self.turn(sid, value)
            with self.assertRaises(ValueError):
                self.call("get_hint", sid, user_id=value)
        with self.assertRaises(ValueError):
            self.start("S2")
        with self.assertRaises(ValueError):
            self.service.call("start_scene", {"skill_id": "S3"})
        for tool in ("unknown", "retry_scene", "coach_review"):
            with self.assertRaises(ValueError):
                self.call(tool, sid)
        for _ in range(4):
            self.turn(sid, "甲的回答")
        for tool in ("coach_review", "retry_scene"):
            with self.assertRaises(ValueError):
                self.call(tool, sid, user_id="乙")
        self.call("end_scene", sid)
        with self.assertRaises(ValueError):
            self.call("coach_review", sid)

    def test_idle_cleanup_and_refresh(self):
        with patch("qiyuan_cloud.scenes.monotonic", return_value=0) as clock:
            old = self.start()["session_id"]
            fresh = self.start()["session_id"]
            clock.return_value = 899
            self.call("get_hint", fresh)
            clock.return_value = 900
            self.timer.call_args.args[1]()
            self.assertNotIn(old, self.service._sessions)
            self.assertIn(fresh, self.service._sessions)
            clock.return_value = 1799
            with self.assertRaises(ValueError):
                self.call("get_hint", fresh)

    def test_concurrent_retry_is_atomic(self):
        sid = self.start()["session_id"]
        for _ in range(4):
            self.turn(sid, "回答")
        with ThreadPoolExecutor(max_workers=2) as pool:
            attempts = [pool.submit(self.call, "retry_scene", sid) for _ in range(2)]
        errors = [f.exception() for f in attempts if f.exception()]
        self.assertEqual(len(errors), 1)
        self.assertIsInstance(errors[0], ValueError)


if __name__ == "__main__":
    unittest.main()
