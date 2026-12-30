"""On-device, bounded practice. No user state survives a call to run_local."""
import re
import time

from qiyuan_cloud.safety import safety_message
from .clients import McpError, _runtime_setting, DeviceFailure
from .router import check_command, clean, command_text, TrainingExit, SwitchTraining, RETRY, choose


# Stable card IDs. Exhibits and visitor questions describe fictional training props.
EXHIBITS = (
    ('guide-01', '欢迎来到能源展厅。我是参观者。请在四十五秒内介绍手摇发电机，摇动手柄就能让灯泡亮起，并邀请我试一试。',
     '摇动|转动|摇一摇|摇起来|摇把|摇手柄|旋转', '灯泡|小灯|灯亮|发光|亮起|点亮',
     '我应该怎样操作手柄？', '我怎么知道发出电了？', '如果我摇得更快，你建议我观察什么？', '手柄', '灯泡的变化'),
    ('guide-02', '欢迎来到声音展厅。我是参观者。请在四十五秒内介绍传声筒，两端用棉线连接，拉紧线就能传话，并邀请我体验。',
     '拉紧|绷紧|拉直|绷直', '听到|听见|传话|传声|声音传|传递声音',
     '这根线要怎么放？', '另一端的人能听到什么？', '如果线松了，你会带我做什么对比？', '棉线', '另一端的声音'),
)
DEBATES = (
    ('debate-01', '学校是否应该延长图书馆开放时间', '晚间值班会增加成本', '晚自习后有些同学没有安静的去处',
     '成本|值班|费用|人手|预算|开支', '自习|安静|去处|空间|学习场地'),
    ('debate-02', '班级是否应该用小组作业代替个人作业', '分工不均会让评价失去公平', '个人作业很难练到协作',
     '公平|分工|贡献|分配|搭便车', '协作|合作|团队|配合'),
)
SPEECHES = (
    ('speech-01', '怎样减少校园食物浪费', '食堂|饭菜|食物|剩饭|光盘|餐食|小份|粮食|剩菜|餐盘|餐厨'),
    ('speech-02', '如何让新生更快融入校园', '新生|入学|学长|学姐|社团|迎新|同伴|结对|新同学'),
)
TEAM_CARD = ('team-01', '怎样缩短团队会议时间', '会议|开会|议程|会前|会后|例会|参会|周会|会题|晨会')
REASON = r'(?:因为|由于|理由是|原因是|这样能|以免|为了|否则|有助于|考虑到)[\w]{3,}'
EXAMPLE = r'(?:比如|例如|举个例子|上周|上次|我们班|我曾|以.{1,8}为例)[\w]{3,}|(?:\d+|[一二三四五六七八九十两百]+)(?:分钟|小时|人次|公斤|千克|天|次|件|份|%|人)'
PROPOSAL = r'(?:建议|应该|可以|不妨|主张|提议|我们要|请大家|试着|让我们|我会|我认为)[\w]{3,}|(?:改为|改成|取消|设立|增加|减少|推行|缩短|安排|实行|限制|提供)[\w]{2,}'
CLOSE = r'(?:最后|总之|因此|所以|从今天|让我们|请大家|总结一下|综上|从现在)[\w]{3,}'
INVITE = '试一试|体验|试试|来试|请您|请你|邀请|动手|要不要|试一下'
HINTS = ('提示', '给我提示', '给点提示')


class EndRound(Exception):
    pass


DONE = re.compile(r'(?:我|我们)?(?:讲|说|答)完了$')
FINISH = '讲完请说我讲完了。'


class NextMember(Exception):
    pass


def hear_answer(robot_io, seconds, long_answer, member=False, minimum=1):
    # A segment spans a real listening window, not invented ASR word timestamps.
    robot_io.before_listen()
    start = time.monotonic()
    deadline = start + seconds
    limit = seconds
    parts = []
    end = start
    while limit > 0:
        try:
            text = clean(robot_io.listen(limit)['transcript'])
        except (TrainingExit, SwitchTraining, DeviceFailure):
            raise
        except Exception:
            robot_io.speak('听写暂时不可用，本轮中止。')
            raise EndRound()
        now = time.monotonic()
        if not text:
            break  # RobotIO has already skipped empty ASR events within this wait.
        if member and command_text(text) in ('下一位', '换人', '跳过'):
            if command_text(text) == '跳过' or len(re.sub(r'[\W_]+', '', ''.join(parts))) < minimum:
                raise NextMember()
            break
        check_command(text)
        if now > deadline + 2:
            robot_io.speak('已超过收听时间，这段不计入练习。')
            return '', start, start
        if text in HINTS:
            if not parts:
                return text, start, now
            break
        content = clean(DONE.sub('', text)) if long_answer else text
        if content:
            parts.append(content)
            end = now
        warning = safety_message('，'.join(parts))
        if warning:
            robot_io.speak(warning)
            raise EndRound()
        if not long_answer or DONE.search(text):
            break
        limit = min(12, deadline - now)
    return '，'.join(parts), start, end


def capture(robot_io, seconds, segment_id, hint='', minimum=1, single_window=False, member=False):
    for attempt in range(1 if single_window else 2):
        text, start, end = hear_answer(robot_io, seconds, seconds >= 30, member, minimum)
        if text in HINTS and hint:
            robot_io.speak(hint + FINISH)
            continue
        if text not in HINTS and len(re.sub(r'[\W_]+', '', text)) >= minimum:
            return {'id': segment_id, 'text': text, 'start_ms': int(start * 1000), 'end_ms': int(end * 1000)}
        if not single_window and not attempt:
            robot_io.speak('刚才没听清，请再说一次。')
    return None


def evidence(segments, pattern, start=0):
    for segment in segments:
        match = re.compile(pattern).search(segment['text'], start)
        if match:
            left = max(0, match.start() - 4)
            return {'segment_id': segment['id'], 'start_ms': segment['start_ms'], 'end_ms': segment['end_ms'],
                    'offset': left, 'quote': segment['text'][left:left + 18]}
    return None


def review(robot_io, title, segments, rubric, success):
    found, missing = [], []
    for name, pattern, tip, *scope in rubric:
        hit = evidence(scope[0] if scope else segments, pattern, scope[1] if len(scope) > 1 else 0)
        if hit:
            found.append((name, hit))
        else:
            missing.append((name, tip))
    sample = found[-1][1] if found else evidence(segments, '.')
    if robot_io.offer_touch:
        robot_io.arm_touch()
    robot_io.speak(title + '。你说了“' + sample['quote'] + '”。')
    if found:
        robot_io.speak('转写里有' + '、'.join(item[0] for item in found) + '的线索。')
    if missing:
        robot_io.speak('还没识别到' + '、'.join(item[0] for item in missing) + '。下次' + missing[0][1])
    else:
        robot_io.speak('下次' + success)
    robot_io.action('cheer')


def guide(robot_io, card):
    key, prompt, how, effect, q1, q2, extension, prop, result = card
    robot_io.speak(prompt + FINISH)
    first = capture(robot_io, 45, key + '-1', '先欢迎观众，再说怎么做、能看到或听到什么。', 4)
    if not first:
        return False
    question = q1 if not evidence([first], how) else q2 if not evidence([first], effect) else extension
    robot_io.action('happy')
    robot_io.speak('我想问，' + question)
    second = capture(robot_io, 30, key + '-2', '指明操作对象，再说一种可观察的变化。', 2)
    if not second:
        return False
    review(robot_io, '讲解复盘', [first, second], [
        ('操作', how, '演示怎样操作' + prop + '。'), ('观察结果', effect, '提醒观众留意' + result + '。'),
        ('邀请互动', INVITE, '用一句“您想亲自试试吗”邀请观众。'),
    ], '先让观众猜一猜结果，再演示。')
    return True


def stance(text):
    if re.search('不反对|不是不|并非不|不一定|未必', text):
        return None
    for pattern in (r'不(?:太|大|怎么)?(?:支持|赞成|同意|主张)|反对|支持|赞成|同意|主张',
                    r'不应该|不该|不应|没(?:有)?必要|应该|有必要'):
        signals = re.findall(pattern, re.split(r'因为|由于|理由是', text, maxsplit=1)[0])
        if signals:
            sides = {not word.startswith(('不', '没', '反')) for word in signals}
            return sides.pop() if len(sides) == 1 else None
    return None


def debate(robot_io, card):
    key, topic, against, favor, concern_a, concern_b = card
    robot_io.speak('辩题是，' + topic + '？请说支持或反对，并给出理由。' + FINISH)
    first = capture(robot_io, 45, key + '-1', '先说支持或反对，再用因为解释。')
    if not first:
        return False
    side = stance(first['text'])
    if side is None:
        robot_io.speak('我没听准立场。请只说支持或反对。')
        choice = capture(robot_io, 15, key + '-side')
        side = stance(choice['text']) if choice else None
        if side is None:
            return False
    concern = concern_a if side else concern_b
    robot_io.speak(('我反对，' + against if side else '我支持，' + favor) + '。请用一个具体事例或数据回应。')
    second = capture(robot_io, 45, key + '-2', '说一次实际经历，具体发生了什么？', 3)
    if not second:
        return False
    if not evidence([second], EXAMPLE):
        question = '能补一个实际例子，并说说它怎样回应我的担心吗？'
    elif not evidence([second], concern):
        question = '这个例子怎么回应我提到的' + (against if side else favor) + '？'
    else:
        question = '如果换一个班级，情况可能不同。你的方案在什么条件下才成立？'
    robot_io.speak(question)
    third = capture(robot_io, 45, key + '-3', '承认一个限制，再说明你的解决办法。', 3)
    if not third:
        return False
    # The opening statement cannot count as a response to a later challenge.
    rubric = [('理由', REASON, '把立场和一个具体原因连起来。'), ('例证', EXAMPLE, '讲清一个真实场景和结果。')]
    rubric.insert(0, ('回应对方顾虑', concern, '先复述对方的顾虑，再解释你的办法。', [second, third]))
    review(robot_io, '观点复盘', [first, second, third], rubric, '主动指出证据的适用范围。')
    return True


def speech(robot_io, card):
    key, topic, keywords = card
    robot_io.speak('我是演讲评委。请用一分钟讲讲' + topic + '。我只看转写，不评价声音。' + FINISH)
    answer = capture(robot_io, 60, key + '-1', '先讲主张，举一个实例，最后号召大家行动。', 6)
    if answer and not evidence([answer], keywords + '|' + PROPOSAL + '|' + CLOSE + '|' + EXAMPLE):
        robot_io.speak('还没听到与题目相关的内容。请再讲一次，' + topic + '？' + FINISH)
        answer = capture(robot_io, 60, key + '-retry', minimum=6, single_window=True)
        if answer and not evidence([answer], keywords + '|' + PROPOSAL + '|' + CLOSE + '|' + EXAMPLE):
            return False
    if not answer:
        return False
    # A closing connective in the introduction is not evidence of a conclusion.
    last_half = len(answer['text']) // 2
    review(robot_io, '演讲反馈', [answer], [
        ('主题', keywords, '开头直接点题。'), ('主张', PROPOSAL, '明确提出一个可执行的办法。'),
        ('例证', EXAMPLE, '补一个亲身经历或具体数量。'), ('收束', CLOSE, '结尾用一句话邀请听众行动。', [answer], last_half),
    ], '把例子与主张之间的因果关系讲清楚。')
    return True


def local_practice(robot_io, skill, hub):
    play, cards = {'S7': (guide, EXHIBITS), 'S8': (debate, DEBATES), 'S9': (speech, SPEECHES)}[skill]
    robot_io.offer_touch = not hub
    if not play(robot_io, cards[0]):
        robot_io.speak('有效转写不足，这轮不评价。')
        return
    if hub:
        robot_io.speak('说重练、换一题、切换到加项目名称或退出。')
        response = capture(robot_io, 15, 'choice', single_window=True)
        choice = response['text'] if response else ''
        if choose(choice):
            raise SwitchTraining(choose(choice))
        if choice not in RETRY + ('换一题', '下一题'):
            return
        index = int(choice in ('换一题', '下一题'))
    else:
        robot_io.speak('摸摸我的头，可以换一题再练一次。')
        if not robot_io.wait_touch(20):
            return
        index = 1
    robot_io.offer_touch = False
    if not play(robot_io, cards[index]):
        robot_io.speak('有效转写不足，这轮不评价。')


def team_size(text):
    text = re.sub('一共', '共', text)
    numbers = re.findall(r'[0-9零一二两三四五六七八九十百]+', text)
    if len(numbers) != 1:
        return 0
    match = re.search(r'([2-8二两三四五六七八])(?:个|人|位|$)', text)
    if not match or numbers[0] != match.group(1):
        return 0
    value = '二' if match.group(1) == '两' else match.group(1)
    return int(value) if value.isdigit() else 2 + '二三四五六七八'.index(value)


def team_row(segment):
    if not segment:
        return None
    content = re.sub(r'[\W_]+|因为|所以|例如|比如|建议|应该|会议|我认为', '', segment['text'])
    if len(content) < 4 or len(set(content)) < 3:
        return None
    elapsed = segment['end_ms'] - segment['start_ms']
    if not 0 <= elapsed <= 62000:
        return None
    markers = [int(bool(evidence([segment], pattern))) for pattern in (PROPOSAL, REASON, EXAMPLE)]
    if not any(markers) or not (evidence([segment], TEAM_CARD[2]) or all(markers[:2])):
        return None
    return {'window_ms': min(60000, elapsed), 'proposal': markers[0], 'reason': markers[1], 'example': markers[2]}


def team(robot_io, client):
    size = 0
    for attempt in range(2):
        robot_io.speak('请只说数字，比如两人。' if attempt else '团队考核只使用匿名序号，请勿说姓名。请说参加人数，二到八人。')
        answer = capture(robot_io, 15, 'count', single_window=True)
        size = team_size(answer['text']) if answer else 0
        if size:
            break
    if not size:
        robot_io.speak('人数未确认，未生成成绩单。')
        return
    robot_io.speak('共%d人。题目是%s。每人六十秒。只统计建议、理由和例证三种文字线索，不作能力评分。' % (size, TEAM_CARD[1]))
    robot_io.speak('讲完请说我讲完了。说下一位可以换人，结束会汇总已完成的回答。')
    rows = []
    stopped = False
    for number in range(1, size + 1):
        row = None
        try:
            for attempt in range(2):
                robot_io.speak('%d号，请说准备好了，或说跳过。' % number if not attempt else '没听清，请说准备好了或跳过。')
                ready = capture(robot_io, 15, 'ready', single_window=True, member=True)
                if ready and re.fullmatch(r'(?:我)?(?:(?:准备)?好[了啦啊]?|开始|可以)', ready['text']):
                    robot_io.speak('请开始，' + TEAM_CARD[1] + '？' + FINISH)
                    segment = capture(robot_io, 60, TEAM_CARD[0] + '-' + str(number), minimum=6, member=True)
                    row = team_row(segment)
                    break
        except NextMember:
            pass
        except TrainingExit:
            stopped = True
            break
        if row:
            hits = [name for key, name in [('proposal', '建议'), ('reason', '理由'), ('example', '例证')] if row[key]]
            robot_io.speak('%d号，识别到%s。' % (number, '、'.join(hits)))
        else:
            robot_io.speak('%d号未确认或有效转写不足，不计入汇总。' % number)
        rows.append(row)
    valid = [row for row in rows if row]
    if not valid:
        robot_io.speak('没有可统计的回答，未生成成绩单。')
        return
    counts = [sum(row[key] for row in valid) for key in ('proposal', 'reason', 'example')]
    robot_io.speak('团队汇总，%d人中%d人可统计。建议%d人，理由%d人，例证%d人。' % (size, len(valid), *counts))
    if stopped:
        return
    robot_io.action('cheer')
    if not client.configured() or _runtime_setting(robot_io.robot, 'QIYUAN_TEAM_EXPORT') != '1':
        robot_io.speak('未开启导出，本次只做口头汇总。')
        return
    robot_io.speak('导出会发送匿名序号、收听时长和线索统计，不发送原话。经全员同意，请说确认导出，否则说退出。')
    decision = capture(robot_io, 15, 'confirm')
    if not decision or decision['text'] != '确认导出':
        robot_io.speak('未导出。')
        return
    try:
        result = client.call_tool('export_team', {'rows': rows})
    except McpError:
        result = None
    if isinstance(result, dict) and result.get('status') == 'exported' and result.get('count') == len(valid):
        robot_io.speak('匿名成绩单已导出到管理员的训练服务。')
    else:
        robot_io.speak('无法确认导出结果，请管理员检查服务和报表目录。')


def run_local(robot_io, client, skill, hub):
    try:
        if skill == 'S10':
            return team(robot_io, client)
        return local_practice(robot_io, skill, hub)
    except EndRound:
        return 'stopped'
