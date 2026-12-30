"""Single-session practice when no administrator has enabled the training service."""
from .advanced import capture, review, FINISH, EXAMPLE, REASON, PROPOSAL, CLOSE


RECALL = [('时间', '周三|星期三', '先说周三。'), ('地点', '图书馆', '补充图书馆这个地点。'),
          ('物品', '学生证', '提醒听众带学生证。')]
BASIC_CARDS = {
    'S1': [
        ('复述教练。周三去图书馆参加读书会，请带学生证。请用自己的话复述。', 60, RECALL),
        ('请复述通知。周五下午三点在操场集合，记得带水。', 60,
         [('时间', '周五|星期五|三点|3点', '补上集合时间。'), ('地点', '操场', '补充集合地点。'), ('物品', '带水|水杯', '补充要带的物品。')])],
    'S2': [(topic, 60, [('主张', PROPOSAL, '先讲你的建议。'), ('理由', REASON, '用因为解释原因。'),
                       ('例证', EXAMPLE, '讲一个实际例子。'), ('收束', CLOSE, '结尾重申你的主张。')])
           for topic in ('请用一分钟说明如何提高小组学习效率。', '请用一分钟谈谈怎样减少上课迟到。')],
    'S3': [(topic, 45, [('行动', '我负责|我做|我把|我先|我组织', '说清你本人做了什么。'),
                        ('结果', '结果|最终|提升|减少|节省|完成', '补充行动带来的结果。'), ('例证', EXAMPLE, '给一个具体例子。')])
           for topic in ('请介绍一次你解决团队分歧的经历。', '请介绍一次你主动改进流程的经历。')],
    'S4': [(topic, 45, [('明确拒绝', '不行|不能|没法|不方便|没时间|无法|拒绝', '清楚说出不能做什么。'),
                        ('替代方案', '改天|明天|可以|建议|不如', '给一个自己能接受的替代方案。')])
           for topic in ('同学请你今晚替他完成作业。请回应。', '同事希望你周末替他值班。请回应。')],
    'S5': [('请用三十秒即兴讲个故事，关键词是' + '、'.join(words) + '。', 30,
            [(word, word, '把' + word + '放进同一个场景。') for word in words])
           for words in [('雨伞', '车站', '约定'), ('钥匙', '操场', '礼物')]],
}


def offline_practice(robot_io, skill):
    if skill == 'S6':
        robot_io.speak('这是同场延迟复测，不查询跨天记录。请记住：周三去图书馆参加读书会，带学生证。')
        robot_io.speak('十秒后再回忆。先想想今天最想读的书。')
        robot_io.sleep(10)
        robot_io.speak('准备好复测请摸摸我的头。')
        if not robot_io.wait_touch(15):
            return
        cards = [('请复述刚才的通知。', 45, RECALL)]
    else:
        cards = BASIC_CARDS[skill]
    for index, (prompt, seconds, rubric) in enumerate(cards):
        robot_io.speak(prompt + FINISH)
        if skill in ('S1', 'S2', 'S5'):
            robot_io.sleep(10 if skill == 'S2' else 3)
            robot_io.speak('请开始。')
        key = skill + '-' + str(index + 1)
        answer = capture(robot_io, seconds, key, '先说最重要的一点，再说细节。', minimum=3)
        if not answer:
            robot_io.speak('没有足够转写，本轮不评价。')
            return
        segments = [answer]
        if skill in ('S3', 'S4'):
            robot_io.speak('追问一下，你具体做了什么，结果怎样？' if skill == 'S3' else '可是我真的很着急。你能给我一个替代方案吗？')
            follow = capture(robot_io, 45, key + '-follow', '结合你能做到的事情来回答。', minimum=2)
            if not follow:
                robot_io.speak('追问未完成，本轮不评价。')
                return
            segments.append(follow)
        robot_io.offer_touch = index + 1 < len(cards)
        review(robot_io, '本机复盘', segments, rubric, '试试用更短的一句话说出重点。')
        if index + 1 < len(cards):
            robot_io.speak('摸摸我的头，可以换一题。')
            if not robot_io.wait_touch(20):
                return
