"""Replay DELIVERY.md against the actual four RPKs with a minimal injected device.

Run with `python -I -X utf8 scripts/smoke_phase2.py` (no service or third party imports).
"""
from pathlib import Path
import runpy
import sys
import tempfile
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
CASES = {
    'speech-judge': (['我建议食堂提供小份饭。例如上周我们班少剩了三公斤饭。最后请大家按需取餐。'], '主题、主张、例证、收束'),
    'exhibit-guide': (['大家好，欢迎来到能源展厅。', '请您转动手柄，灯泡就会亮起，试试吧。'], '操作、观察结果、邀请互动'),
    'viewpoint-debate': (['我支持，因为晚上需要安静的学习场地。', '比如上周只增加了一人值班。', '可以限定考试周开放，控制成本。'], '什么条件'),
    'team-assessment': (['两人', '准备好了', '我建议会前发议程，因为能减少讨论。例如上周节省了十分钟。', '跳过'], '2人中1人可统计。建议1人，理由1人，例证1人'),
}


class Device:
    def __init__(self, answers):
        self.answers = iter(answers)
        self.spoken = []

    def play_tts_sync(self, text):
        self.spoken.append(text)
        return True

    def listen(self, timeout):
        return {'segments': [{'text': next(self.answers, '')}]}

    def wait_touch(self, timeout):
        return False


def main():
    for slug, (answers, expected) in CASES.items():
        bot = Device(answers)
        path = ROOT / 'dist' / '0.4.0' / (slug + '-0.4.0.rpk')
        with tempfile.TemporaryDirectory() as tmp, ZipFile(path) as package:
            package.extractall(tmp)
            sys.path.insert(0, tmp)
            try:
                runpy.run_path(str(Path(tmp) / 'src/main.py'), init_globals={'robot': bot}, run_name='app')
            finally:
                sys.path.pop(0)
                for name in list(sys.modules):
                    if name == 'src' or name.startswith('src.'):
                        del sys.modules[name]
        if expected not in ''.join(bot.spoken):
            raise AssertionError((slug, expected, bot.spoken))
        print('PASS', slug, expected)


if __name__ == '__main__':
    main()
