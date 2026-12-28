import hashlib
import re


NAMES = {'S1': '复述教练', 'S2': '一分钟结构化表达', 'S3': '模拟面试',
         'S4': '拒绝与边界对练', 'S5': '即兴表达', 'S6': '到期复习',
         'S7': '讲解员训练', 'S8': '观点对练', 'S9': '演讲评委'}
ALIASES = {
    'S1': ('复述',), 'S2': ('结构化', '一分钟', '没逻辑', '没有逻辑'),
    'S3': ('面试',), 'S4': ('拒绝', '边界'), 'S5': ('即兴', '临场发挥'),
    'S6': ('复习', '今天练什么', '不知道练什么'),
    'S7': ('讲解', '展厅', '展馆'), 'S8': ('观点', '辩论'), 'S9': ('演讲', '评委'),
}
MENU = '想练复述、结构化表达、面试、拒绝、即兴、复习、讲解、观点对练，还是演讲？也可以说退出。'
STOP_WORDS = {'退出', '停止', '结束', '不练了', '结束练习', '停止练习', '退出练习', '取消'}


class TrainingExit(Exception):
    pass


class SwitchTraining(Exception):
    def __init__(self, target=None):
        self.target = target


def clean(text):
    return str(text or '').strip(' \t\r\n，。！？!?')


def choose(text):
    text = clean(text)
    direct = text.upper()
    if direct in NAMES:
        return direct
    matches = [skill for skill, words in ALIASES.items() if any(w in text for w in words)]
    return matches[0] if len(matches) == 1 else None


def check_command(text):
    text = clean(text)
    if text in STOP_WORDS:
        raise TrainingExit()
    if text in ('换一种练习', '切换训练', '返回菜单', '换个训练', '换人', '下一位'):
        raise SwitchTraining('NEW_USER' if text in ('换人', '下一位') else None)
    if re.match(r'^(?:切换到|切换成|换成|我要练|改练)', text):
        raise SwitchTraining(choose(text))


def register_learner_id(robot_io):
    """Use a spoken nickname/code to derive a stable anonymous learner id."""
    text = clean(robot_io.listen(20).get('transcript', ''))
    if not text:
        return ''
    check_command(text)
    if len(text) > 64:
        text = text[:64]
    digest = hashlib.sha256(text.casefold().encode('utf-8')).hexdigest()[:20]
    return 'learner-' + digest


def run_hub(robot_io, client, user_id, initial='', stable_user=False):
    from uuid import uuid4
    from .flow import run

    robot_io.speak('我是拾语表达教练。说切换到加项目名称可以换练习，说换人可以交给下一位。')
    target = choose(initial)
    while True:
        try:
            if not target:
                robot_io.speak(MENU)
                text = clean(robot_io.listen(20)['transcript'])
                if not text:
                    break
                check_command(text)
                target = choose(text)
                if not target:
                    robot_io.speak('请一次选择一个训练项目。')
                    continue
            if target == 'S6' and not stable_user:
                robot_io.speak('复习需要练习者标识。请说一个昵称或编号完成登记；也可以直接说其他训练项目。')
                registration_text = clean(robot_io.listen(20).get('transcript', ''))
                if not registration_text:
                    target = None
                    continue
                check_command(registration_text)
                alternative = choose(registration_text)
                if alternative and alternative != 'S6':
                    target = alternative
                    continue
                digest = hashlib.sha256(registration_text.casefold().encode('utf-8')).hexdigest()[:20]
                user_id, stable_user = 'learner-' + digest, True
            robot_io.speak('开始' + NAMES[target] + '。')
            status = run(robot_io, client, target, user_id, hub=True)
            if status in ('error', 'stopped'):
                break
            target = None
        except SwitchTraining as change:
            target = change.target
            if target == 'NEW_USER':
                user_id, stable_user, target = 'guest-' + uuid4().hex, False, None
                robot_io.speak('已切换到新的访客练习，不使用上一位的复习记录。')
        except TrainingExit:
            break
    robot_io.speak('今天就练到这里，下次见。')
