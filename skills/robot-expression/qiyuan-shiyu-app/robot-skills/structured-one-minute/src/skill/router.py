import hashlib
import uuid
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
STOP_WORDS = {'退出', '停止', '结束', '不练', '不想练', '我不想练', '结束练习', '停止练习', '退出练习', '取消'}


class TrainingExit(Exception):
    pass


class SwitchTraining(Exception):
    def __init__(self, target=None):
        self.target = target


def clean(text):
    return str(text or '').strip(' \t\r\n，。！？!?')


def choose(text):
    text = clean(text)
    text = re.sub(r'一分钟(?=演讲)', '', text)
    direct = text.upper()
    if direct in NAMES:
        return direct
    matches = [skill for skill, words in ALIASES.items() if any(w in text for w in words)]
    return matches[0] if len(matches) == 1 else None


RETRY = ('再练一次', '重练', '再来一次', '再练一遍', '再念一遍')
LOCAL_MENU = '想练讲解、观点对练还是演讲？可以说退出。'


def command_text(text):
    return re.sub(r'[吧了啦]+$', '', re.sub(r'^(?:我要|请|我想)+', '', clean(text)))


def check_command(text):
    text = command_text(text)
    if text in STOP_WORDS:
        raise TrainingExit()
    if text in ('换一种练习', '切换训练', '返回菜单', '换个训练', '换人', '下一位'):
        raise SwitchTraining('NEW_USER' if text in ('换人', '下一位') else None)
    if text == '切换到':
        raise SwitchTraining('PENDING')
    if text.startswith('切换到') and choose(text[3:]):
        raise SwitchTraining(choose(text[3:]))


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
    from .flow import run

    online = client.configured()
    target = choose(initial)
    pending = False
    repeat_menu = False
    misses = 0
    while misses < 3:
        try:
            if not target:
                if not pending:
                    robot_io.speak('请只说一项，比如演讲。' if misses and not repeat_menu else MENU if online else LOCAL_MENU)
                repeat_menu = False
                text = clean(robot_io.listen(4 if pending else 20)['transcript'])
                split, pending = pending, False
                if not text:
                    if split:
                        continue
                    break
                check_command(text)
                target = choose(text)
                if '团队考核' in text or '团队表达考核' in text or text.upper() == 'S10':
                    target = None
                    robot_io.speak('团队表达考核请单独启动。')
                if not target:
                    misses += 1
                    continue
            if not online and target not in ('S7', 'S8', 'S9'):
                robot_io.speak('未配置训练服务，请另选本机项目，或单独启动该项目做本机练习。')
                target = None
                misses += 1
                repeat_menu = True
                continue
            misses = 0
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
                digest = hashlib.sha256(registration_text[:64].casefold().encode('utf-8')).hexdigest()[:20]
                user_id, stable_user = 'learner-' + digest, True
            robot_io.speak('开始' + NAMES[target] + '。')
            status = run(robot_io, client, target, user_id, hub=True)
            if status == 'stopped':
                return
            if status == 'error':
                online = False
            target = None
        except SwitchTraining as change:
            target = change.target
            if target == 'PENDING':
                target, pending = None, True
            elif target == 'NEW_USER':
                user_id, stable_user, target = 'guest-' + uuid.uuid4().hex[:20], False, None
                robot_io.speak('已切换到新的访客练习，不使用上一位的复习记录。')
        except TrainingExit:
            break
    robot_io.speak('今天就练到这里，下次见。')
