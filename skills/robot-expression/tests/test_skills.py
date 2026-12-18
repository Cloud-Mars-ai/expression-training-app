import importlib.util
from io import BytesIO
import json
from pathlib import Path
import re
import unittest
from zipfile import ZipFile


ROOT = Path(__file__).resolve().parents[1]
PRIME = ROOT / "primehub"
SIMULATOR = ROOT / "command-verification-coach" / "scripts" / "simulate.py"


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


builder = load("builder", PRIME / "build_packages.py")
sim = load("sim", SIMULATOR)


class SkillInventory(unittest.TestCase):
    def test_twelve_independent_skills_with_six_cards_each_and_valid_links(self):
        files = sorted(ROOT.glob("*/SKILL.md"))
        self.assertEqual(len(files), 12)
        found_ids = []
        for path in files:
            with self.subTest(skill=path.parent.name):
                text = path.read_text(encoding="utf-8")
                header = re.match(
                    r"\A---\nname: ([a-z0-9]+(?:-[a-z0-9]+)*)\ndescription: (.+)\n---\n",
                    text,
                )
                self.assertIsNotNone(header)
                self.assertEqual(header[1], path.parent.name)
                number = re.search(r"^# S(\d\d) · ", text, re.M)[1]
                self.assertIn(f"S{number}", header[2])
                found_ids.append(number)
                cards = path.parent / "references" / "scenarios.md"
                names = re.findall(rf"^\| {number}-([A-F]) \|", cards.read_text(encoding="utf-8"), re.M)
                self.assertEqual(names, list("ABCDEF"))
                self.assertIn("确认", text)
                self.assertIn("专项观察点", text)
                for target in re.findall(r"\[[^\]]+\]\(([^)]+)\)", text):
                    self.assertTrue((path.parent / target).is_file(), target)
                index = (ROOT / "README.md").read_text(encoding="utf-8")
                self.assertIn(f"({path.parent.name}/SKILL.md)", index)
        self.assertEqual(set(found_ids), {f"{i:02d}" for i in range(1, 13)})


class FakeRobot:
    def __init__(self, touches, tts_results=None):
        self.touches = iter(touches)
        self.tts_results = iter(tts_results or [])
        self.calls = []

    def wait(self, event, seconds):
        self.calls.append(("wait", event, seconds))
        return next(self.touches)

    def play_tts_sync(self, message):
        self.calls.append(("tts", message))
        return next(self.tts_results, True)


class NativePackages(unittest.TestCase):
    def test_all_archives_layout_and_freshness(self):
        found = set()
        for skill_id, card in builder.load_cards().items():
            with self.subTest(skill=skill_id):
                filename, data = builder.build_one(skill_id, card, builder.DEFAULT_SDK)
                found.add(filename)
                self.assertEqual((PRIME / "packages" / filename).read_bytes(), data)
                with ZipFile(BytesIO(data)) as archive:
                    self.assertIsNone(archive.testzip())
                    self.assertEqual(set(archive.namelist()), {"skill.md", "cfg/", "cfg/pkg.yaml", "src/", "src/main.py"})
                    self.assertIn(f"name: {filename[:-4]}\n", archive.read("skill.md").decode())
                    self.assertIn(f"package_name: {filename[:-4]}\n", archive.read("cfg/pkg.yaml").decode())
        self.assertEqual({f.name for f in (PRIME / "packages").glob("*.rpk")}, found)

    def test_all_native_python_entries_under_fake_robot(self):
        for skill_id, card in builder.load_cards().items():
            with self.subTest(skill=skill_id):
                _, data = builder.build_one(skill_id, card, builder.DEFAULT_SDK)
                with ZipFile(BytesIO(data)) as archive:
                    source = archive.read("src/main.py")
                robot, logs = FakeRobot([True] * (len(card["steps"]) + 1)), []
                exec(compile(source, "src/main.py", "exec"), {"__name__": "__main__", "robot": robot, "log": logs.append})
                self.assertEqual(logs, ["yanxu: guided-complete"])
                self.assertEqual([call[1] for call in robot.calls if call[0] == "tts"][1:-1], card["steps"])
                self.assertEqual([call[1:] for call in robot.calls if call[0] == "wait"], [("touch", 120)] * (len(card["steps"]) + 1))

    def test_timeout_does_not_show_next_card(self):
        runtime = load("runtime", PRIME / "guided_runtime.py")
        robot, logs = FakeRobot([False]), []
        self.assertEqual(runtime.run(robot, logs.append, "title", ["next"]), "touch-timeout")
        self.assertEqual([call[0] for call in robot.calls], ["tts", "wait"])
        self.assertEqual(logs, ["yanxu: touch-timeout"])

    def test_tts_failure_stops_sequence(self):
        runtime = load("runtime", PRIME / "guided_runtime.py")
        robot, logs = FakeRobot([True], [True, False]), []
        self.assertEqual(runtime.run(robot, logs.append, "title", ["next", "then"]), "tts-failed")
        self.assertEqual([call[0] for call in robot.calls], ["tts", "wait", "tts"])
        self.assertEqual(logs, ["yanxu: tts-failed"])

    def test_non_example_sdk_can_be_selected(self):
        _, data = builder.build_one("S01", builder.load_cards()["S01"], "v1.2.3")
        with ZipFile(BytesIO(data)) as archive:
            self.assertIn(b'sdk_version: "v1.2.3"', archive.read("cfg/pkg.yaml"))


def draft(event_id="p", order=None, scope="title", action="preview"):
    return {"id": event_id, "type": "submit", "plan": {"action": action, "orderedIds": ["C", "B"] if order is None else order, "scope": scope}}


def confirm(number=1, event_id="c"):
    return {"id": event_id, "type": "confirm", "revision": number}


class CommandSimulator(unittest.TestCase):
    def test_demo(self):
        example = (SIMULATOR.parents[1] / "assets" / "demo-events.json").read_text(encoding="utf-8")
        data = json.loads(example)
        result = sim.replay(data["scenarioId"], data["events"])
        self.assertEqual(result["receipt"]["observedResult"], {
            "orderedIds": ["C", "B"], "scope": "title", "preview": ["注意事项", "活动流程"],
        })

    def test_plan_does_not_execute_on_submit(self):
        result = sim.replay("12-a", [draft()])
        self.assertEqual(result["status"], "awaiting-confirmation")
        self.assertIsNone(result["receipt"])

    def test_new_version_rejects_old_confirmation(self):
        events = [draft(), draft("p2", ["B", "C"]), confirm()]
        self.assertIsNone(sim.replay("12-a", events)["receipt"])
        result = sim.replay("12-a", [*events, confirm(2, "c2")])
        self.assertEqual(result["receipt"]["observedResult"]["orderedIds"], ["B", "C"])

    def test_invalid_revision_also_invalidates_old_draft(self):
        result = sim.replay("12-a", [draft(), draft("bad", order=[]), confirm()])
        self.assertIsNone(result["receipt"])
        self.assertEqual(result["trace"][1]["reason"], "invalid-object-order")

    def test_cancel_is_terminal(self):
        result = sim.replay("12-a", [draft(), {"id": "x", "type": "cancel"}, confirm()])
        self.assertEqual(result["status"], "cancelled")
        self.assertIsNone(result["receipt"])

    def test_bad_actions_and_parameters_produce_no_receipt(self):
        for bad in (draft(action="move"), draft(order=["D"]), draft(order=["A", "A"]), draft(scope=None)):
            result = sim.replay("12-a", [bad, confirm()])
            self.assertEqual(result["trace"][0]["outcome"], "rejected-plan")
            self.assertIsNone(result["receipt"])

    def test_duplicates_do_not_repeat_simulation(self):
        result = sim.replay("12-a", [draft(), confirm(), confirm(), confirm(event_id="c2")])
        self.assertEqual([step["outcome"] for step in result["trace"]], [
            "plan-ready", "executed", "duplicate-ignored", "terminal-ignored",
        ])

    def test_reused_id_with_new_content_fails_closed(self):
        with self.assertRaisesRegex(ValueError, "reused"):
            sim.replay("12-a", [draft(), draft(order=["A"])])

    def test_blocked_fixture_has_no_partial_preview(self):
        result = sim.replay("12-f", [draft(order=["A", "C"], scope="full"), confirm()])
        self.assertEqual(result["status"], "execution-failed")
        self.assertEqual(result["receipt"]["reason"], "object-unavailable")
        self.assertIsNone(result["receipt"]["observedResult"])

    def test_full_scope_and_early_confirmation(self):
        result = sim.replay("12-b", [confirm(), draft(order=["B"], scope="full"), confirm(event_id="c2")])
        self.assertEqual(result["trace"][0]["outcome"], "confirmation-rejected")
        self.assertIn("：", result["receipt"]["observedResult"]["preview"][0])


if __name__ == "__main__":
    unittest.main()
