"""Exercise real release archives, without cloud imports, cache resets or robot access."""
import hashlib
import json
import os
from pathlib import Path
import runpy
import sys
import tempfile
from types import ModuleType
from unittest.mock import patch
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
VERSION = '0.4.1'
CASES = {
    'speech-judge': (['我建议食堂', '', '提供小份饭', '例如上周我们班少剩了三公斤饭', '最后请大家按需取餐', '我讲完了'], '主题、主张、例证、收束'),
    'exhibit-guide': (['大家好欢迎来到能源展厅', '我来告诉您怎么操控这个手柄', '转动手柄灯泡就会亮起请您试试我讲完了', '看看灯泡亮度我说完了'], '操作、观察结果、邀请互动'),
    'viewpoint-debate': (['我不太同意', '因为晚上没几个人去我讲完了', '比如上周自习室只有三个人我讲完了', '考试周例外我讲完了'], '观点复盘'),
    'team-assessment': (['我们两个人', '准备好啦', '我建议会议', '只讨论争议项因为可以节省时间', '例如上周少开十分钟', '我讲完了', '我好了', '下一位'], '2人中1人可统计。建议1人，理由1人，例证1人'),
    'shiyu-expression-coach': (['', '面试', '讲解', '切换到', '观点对练', '返回菜单', '我想练一分钟演讲', '退出吧'], '开始演讲评委'),
    'retell-coach': (['周三去图书馆', '带学生证我讲完了'], '时间、地点、物品'),
    'structured-one-minute': (['我建议分组学习', '因为可以互相帮助', '比如上周一起学习', '最后请大家试一试我讲完了'], '主张、理由、例证、收束'),
    'interview-followup': (['我负责协调时间我讲完了', '例如上周我们最终完成项目我讲完了'], '行动、结果、例证'),
    'boundary-practice': (['今晚我不能帮你我说完了', '明天可以教你方法我说完了'], '明确拒绝、替代方案'),
    'keyword-improv': (['我撑着雨伞站在车站', '等着赴约定的人我讲完了'], '雨伞、车站、约定的线索'),
    'spaced-review': (['周三去图书馆带学生证我讲完了'], '时间、地点、物品'),
}


class Device:
    """Each wait receives one final ASR event, including empty noise; tails occur before 0.8 s."""
    def __init__(self, answers, touch=False):
        self.answers = list(answers)
        self.touch = touch
        self.spoken = []
        self.waits = []
        self.now = 100.0
        self.said = None
        self.calls = []

    def advance(self, seconds):
        self.now += seconds

    def play_tts_sync(self, text):
        self.spoken.append(text)
        self.said = self.now
        return True

    def wait(self, kind, timeout):
        self.waits.append((kind, timeout))
        if kind == 'touch':
            if self.touch and timeout >= 1:
                self.touch = False
                return True
            return False
        if kind == 'time':
            self.advance(timeout)
            return True
        if kind != 'asr_heard' or timeout <= 0:
            raise AssertionError((kind, timeout))
        if self.said is not None and self.now - self.said < 0.79999:
            self.calls.append('echo')
            self.advance(0.13)
            self.text = '把是天'
            return True
        if not self.answers:
            self.advance(timeout + 0.05)
            return False
        item = self.answers.pop(0)
        delay, self.text = item if isinstance(item, tuple) else (1.4, item)
        self.advance(min(timeout, delay))
        return delay <= timeout

    def get_asr_result(self):
        return {'text': self.text, 'event_id': len(self.waits), 'confidence': 0.95, 'language': 'zh'}

    def http_post(self, *args, **kwargs):
        self.calls.append('network')
        raise AssertionError('Unexpected network')

    def play_animation(self, *args):
        self.calls.append('motion')
        raise AssertionError('Motion must be off by default')


def launch(path, bot, entry='main.py'):
    with tempfile.TemporaryDirectory() as tmp, ZipFile(path) as source:
        if source.testzip() or source.read('main.py') != source.read('src/main.py'):
            raise AssertionError(path.name)
        source.extract(entry, tmp)
        with patch.dict(os.environ, {k: '' for k in os.environ if k.startswith('QIYUAN_')}), \
                patch('time.sleep', bot.advance), patch('time.monotonic', lambda: bot.now):
            return runpy.run_path(str(Path(tmp) / entry), init_globals={'robot': bot}, run_name='app')


def main():
    directory = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / 'dist' / VERSION
    manifest = json.loads((ROOT / 'SHA256SUMS.json').read_text(encoding='utf8'))
    if set(manifest) != {slug + '-' + VERSION + '.rpk' for slug in CASES}:
        raise AssertionError('Not exactly the 11 expected RPKs')
    other = ModuleType('src')  # Already loaded by an unrelated app, not a namespace package.
    sys.modules['src'] = other
    for entry in ('src/main.py', 'main.py'):
        for slug, (answers, expected) in CASES.items():
            bot = Device(answers, slug == 'spaced-review')
            path = directory / (slug + '-' + VERSION + '.rpk')
            if hashlib.sha256(path.read_bytes()).hexdigest() != manifest[path.name]:
                raise AssertionError(path.name)
            launch(path, bot, entry)
            spoken = ''.join(bot.spoken)
            if (expected not in spoken or bot.answers or bot.calls or '刚才没听清' in spoken
                    or '超过收听时间' in spoken or sys.modules['src'] is not other):
                raise AssertionError((slug, bot.spoken, bot.answers, bot.calls))
            if slug == 'shiyu-expression-coach' and ('开始模拟面试' in spoken or '开始观点对练' not in spoken):
                raise AssertionError(spoken)
            if slug == 'viewpoint-debate' and '我支持' not in spoken:
                raise AssertionError(spoken)
            print('PASS', entry, slug, expected)


if __name__ == '__main__':
    main()
