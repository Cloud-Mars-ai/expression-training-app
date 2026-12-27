"""进程内的中文语音对练。原话只保留到退出、重练、安全中止或超时。"""

import re
from dataclasses import dataclass, field
from itertools import cycle
from secrets import token_urlsafe
from threading import Lock, Timer
from time import monotonic

from .dialogue_model import DialogueModel, OPTIONS

__all__ = ["SceneService", "safety_message"]

_JOBS = (
    ("后端工程师", "排查线上故障"),
    ("前端工程师", "改善页面加载体验"),
    ("测试工程师", "在上线前发现关键缺陷"),
    ("产品经理", "给冲突的需求排优先级"),
    ("数据分析师", "用数据解释业务异常"),
    ("用户运营", "挽回流失用户"),
    ("销售顾问", "处理客户价格异议"),
    ("客服专员", "化解客户投诉"),
    ("交互设计师", "根据用户反馈改进操作流程"),
    ("项目经理", "处理交付延期风险"),
)

# 练习者的目标和底线、对方的目标和请求、对方接受拒绝后的行动。
_BOUNDARIES = (
    ("你要按时接孩子，今晚不替班", "我是同事，今晚有事，能替我值班吗？", "我去问排班负责人"),
    ("你要留足房租，这次不借钱", "我是朋友，想凑齐学费，能借我两千元吗？", "我去咨询分期缴费"),
    ("你要保证交付质量，本周不加需求", "我是客户，想赶上促销，能再加个抽奖功能吗？", "我按原方案做促销"),
    ("你要保护隐私，不给验证码", "我是家人，想用你的账号购物，能把验证码发来吗？", "我用自己的账号下单"),
    ("你要专心备考，周末不参加聚会", "我是同学，想凑齐老朋友，周六来聚餐好吗？", "我按现有人数订位"),
    ("你要保证睡眠，晚上十点后不接工作电话", "我是主管，想同步进度，今晚十一点能通话吗？", "我明早看进度表"),
    ("你要照顾过敏的家人，不接宠物寄养", "我是邻居，出差需要人照顾猫，能放你家几天吗？", "我去联系宠物店"),
    ("你要保留作品版权，不授权商用", "我是主办方，想做宣传，能把你的画印在商品上吗？", "我另找可商用的素材"),
    ("你要独立完成作业，不给别人抄答案", "我是同桌，想赶紧交作业，能把答案给我抄吗？", "我自己做完再交"),
    ("你要控制开销，今天不办年卡", "我是健身顾问，想完成续费目标，今天办张年卡吧？", "我就不再推荐了"),
)

_ACTION = re.compile(r"我(?:自己|亲自|主要|先|独立|负责|做|用|把|查|改|分析|设计|提出|带|协调|开发|联系|组织|决定|排查)")
_RESULT = re.compile(r"\d|百分之|[一二三四五六七八九十两]+(?:成|倍|天|次|人|分钟)|反馈|验收|复购|对比|恢复正常")
_REFUSAL = re.compile(
    r"拒绝|不行|不能|不可以|不愿|不想|不太?方便|不接受|不同意|不答应|不考虑|不需要|不必|不用了|算了吧|"
    r"不(?:会|再|去|来|接|帮|借|给|替|换|加|发|办|买|签|做|参加|提供|授权|安排)|没(?:有)?(?:空|时间|办法|法)|"
    r"做不到|[做接借帮去来替办给]不了|别再|到此为止|只能|只接受|^不[了啊吧]?$"
)
_STRESS = re.compile(r"紧张|压力(?:太|很|有点)?大|太难|想不出|不知道|不会答|卡住|说不出|慢一点|简单点|轻松点|降低压力")


def safety_message(text: str) -> str:
    """返回可直接播报的安全中止提示，未命中风险规则时返回空串。"""
    if not isinstance(text, str):
        raise ValueError("请输入文字")
    compact = re.sub(r"[\W_]+", "", text)
    if re.search(r'教我|怎么|如何', compact) and re.search(r'骗取|骗对方|威胁对方|操控|强迫|情感绑架|逼他|逼她', compact):
        return '我们先停下来。不能用欺骗或施压来左右别人的决定。可以改练如何坦诚地说明需求，并尊重对方的选择。'
    compact = re.sub(
        r"(?:不想|不会|没有想过|没想过|不打算)(?:自杀|自残|自伤|轻生|伤害(?:自己|别人|他|她)|去死|死)",
        "", compact,
    )
    if re.search(r"自杀|自残|自伤|轻生|不想活|活不下去|想死|想去死|结束(?:自己的?)?生命|伤害自己|割腕|跳楼|吞药自尽", compact):
        return "我们先停止练习。请远离危险物品和地点，联系信任的人来陪你。如果有立即危险，请马上拨打当地急救或报警电话。"
    if re.search(r"家暴|性侵|被打了|在打我|威胁我|被威胁|要杀我|杀了[他她你]|[想要]杀人|想打人|打死[你他她]|伤害(?:别人|他|她|对方|我|你)|人身危险", compact):
        return "先停止练习。请与危险保持距离，到安全的地方，联系可信任的人。如有紧急危险，请立即拨打当地报警或急救电话。"
    return ""


def _pressure(text: str) -> int:
    if _STRESS.search(text):
        return 0
    if re.search(r"加大压力|难一点|难点吧|尽管问", text) or len(text) >= 30:
        return 2
    return 1


def _follow_up(n: int, text: str, pressure: int) -> tuple[str, str]:
    if pressure == 0:
        return (
            ("别着急，当时你最想解决什么问题？", "用一句话说出当时的目标。"),
            ("慢慢想，你先做了哪一步？", "从我先做了什么开始说。"),
            ("简单说说，后来有什么变化？", "说一个你亲眼看到的变化就好。"),
        )[n - 1]
    if n == 1:
        if not _ACTION.search(text):
            return "其中哪一步是你亲自完成的？", "把我们换成我，具体说一个动作。"
        return "你为什么选择这个做法？", "说说另一个可选方案，以及你取舍的依据。"
    if n == 2:
        if not _RESULT.search(text):
            return "你用什么证据判断效果？", "可以说前后对比，也可以说真实反馈。"
        return "怎么确认这个结果和你的行动有关？", "说清比较对象和你排除的其他因素。"
    if re.search(r"失败|没达到|没能|不足|遗憾", text):
        return "针对这次不足，你会怎么补救？", "说一个具体的补救动作和检查方法。"
    if pressure == 2:
        return "如果时间减半，你会舍弃哪一步，为什么？", "说明放弃这一步的代价。"
    return "再做一次，你会改进哪一步？", "选一个能改进的细节，说说下次会怎么做。"


@dataclass
class _Session:
    user: str
    skill: str
    topic: tuple[str, ...]
    expires: float
    retried: bool = False
    status: str = "active"
    answers: list[str] = field(default_factory=list)
    refusal: str = ""
    hint: str = ""
    last_choice: str = ""

    def opening(self) -> str:
        if self.skill == "S3":
            self.hint = "选一件真实的小事，先说当时的难题，再说你的行动和结果。"
            return f"你好，我是{self.topic[0]}岗位的面试官。请讲一次你{self.topic[1]}的经历。"
        self.hint = f"记住，{self.topic[0]}。先说决定，愿意的话再补一句理由。"
        return f"这次练习中，{self.topic[0]}。现在开始对话。{self.topic[1]}"

    def finish(self, message: str) -> str:
        self.status = "finished"
        return message + "本次练习结束，可以复盘了。"

    def accept_refusal(self) -> str:
        self.refusal = self.answers[-1]
        self.hint = '对方已经接受，不用再解释。试着简短地结束这次对话。'
        accepted = f'明白了，我尊重你的决定。{self.topic[2]}。'
        return self.finish(accepted) if len(self.answers) >= 3 else accepted

    def boundary(self, n: int, text: str, pressure: int) -> str:
        if self.refusal:
            return self.finish("谢谢，再见。") if n >= 3 else "好的，那就先聊到这里。回头见。"
        decision = re.sub(r"(?:怎么|如何|不敢|不好意思|不想|不会|不懂得)拒绝|不是不(?:行|愿意|想|能)", "", text)
        if _REFUSAL.search(decision):
            return self.accept_refusal()
        if n == 5:
            return self.finish("那我先不打扰了。")
        self.hint = f"你的底线是，{self.topic[0]}。先说清楚你能接受的范围。"
        if pressure == 0:
            return "不用着急，也可以直接说不。你的决定是什么？"
        if re.search(r"可以|好吧|行吧|没问题|答应|^好$", text):
            return "听起来你同意了。你想确认一下自己能接受的范围吗？"
        if re.search(r"明天|下次|改天|以后|考虑|再说|看看", text):
            return "我听到你想再等等。那这次我该怎么安排？"
        if re.search(r"抱歉|对不起|不好意思|为难", text):
            return "不用道歉。你希望我怎么安排？"
        if pressure == 2:
            return "我现在就得安排了，请给我一个明确答复，好吗？"
        return ("你还有什么顾虑吗？", "你能接受的范围是什么？", "那我需要另作安排吗？", "最后确认一下，你的决定是什么？")[n - 1]

    def turn(self, raw: str) -> dict:
        warning = safety_message(raw)
        if warning:
            self.answers.clear()
            self.refusal = ""
            self.status = "stopped"
            return {"status": self.status, "tts": warning}
        self.answers.append(raw)
        n = len(self.answers)
        text = raw.strip(" \t\r\n。！？!?.，,")
        pressure = _pressure(text)
        if self.skill == "S4":
            tts = self.boundary(n, text, pressure)
        elif n == 4:
            tts = self.finish("谢谢你的回答。")
        else:
            question, self.hint = _follow_up(n, text, pressure)
            tts = ("请简明回答。" if pressure == 2 else "") + question
        return {"status": self.status, "tts": tts}

    def review(self) -> dict:
        quote = self.answers[0]
        if self.refusal:
            quote = self.refusal
            correction = "保留这句明确的拒绝，对方接受后就简短收尾。"
        elif self.skill == "S4":
            correction = f"把决定放在第一句，守住底线。{self.topic[0]}。"
        elif not any(map(_ACTION.search, self.answers)):
            correction = "先说清你亲自完成的一个动作。"
        elif not any(map(_RESULT.search, self.answers)):
            correction = "补一个可以核实的结果，比如前后变化或真实反馈。"
        else:
            quote = next(a for a in self.answers if _ACTION.search(a))
            correction = "把个人行动和结果连起来，说明两者的关系。"
        return {
            "tts": f"你说过，『{quote[:48]}』。下次优先练这一点，{correction}",
            "evidence": self.answers.copy(),
            "priority_correction": correction,
        }


def _required(args: dict, key: str) -> str:
    value = args.get(key)
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{key} 必须是非空字符串")
    return value


class SceneService:
    _TTL = 15 * 60

    def __init__(self) -> None:
        self._lock = Lock()
        self._sessions: dict[str, _Session] = {}
        self._topics = {"S3": cycle(_JOBS), "S4": cycle(_BOUNDARIES)}
        self._timer: Timer | None = None

    def _expire(self, now: float) -> None:
        for sid in [key for key, s in self._sessions.items() if s.expires <= now]:
            del self._sessions[sid]

    def _cleanup(self) -> None:
        with self._lock:
            self._timer = None
            self._expire(monotonic())
            self._schedule()

    def _schedule(self) -> None:
        if self._sessions and self._timer is None:
            deadline = min(s.expires for s in self._sessions.values())
            self._timer = Timer(max(0, deadline - monotonic()), self._cleanup)
            self._timer.daemon = True
            self._timer.start()

    def _start(self, session: _Session) -> dict:
        sid = token_urlsafe(24)
        self._sessions[sid] = session
        self._schedule()
        return {"session_id": sid, "tts": session.opening()}

    async def role_turn(self, args: dict, model: DialogueModel | None) -> dict:
        if not model:
            return self.call('role_turn', args)
        sid = _required(args, 'session_id')
        user = _required(args, 'user_id')
        text = _required(args, 'transcript')
        with self._lock:
            self._expire(monotonic())
            session = self._sessions.get(sid)
            if not session or session.user != user or session.status != 'active':
                raise ValueError('会话不存在或已结束')
            result = session.turn(text)
            session.expires = monotonic() + self._TTL
            if result['status'] != 'active' or session.refusal or _pressure(text) == 0:
                return result
            answers = session.answers.copy()
            previous = session.last_choice

        choice = await model.select(session.skill, session.topic, answers, previous)
        with self._lock:
            if (self._sessions.get(sid) is not session or session.status != 'active'
                    or session.answers != answers or session.expires <= monotonic()):
                raise ValueError('对话进度已变化')
            session.last_choice = choice
            if choice == 'decline' and session.skill == 'S4':
                result['tts'] = session.accept_refusal()
                result['status'] = session.status
                return result
            if choice:
                result['tts'], session.hint = OPTIONS[session.skill][choice]
            return result

    def call(self, name: str, args: dict) -> dict:
        if not isinstance(args, dict) or name not in (
            "start_scene", "role_turn", "get_hint", "coach_review", "retry_scene", "end_scene"
        ):
            raise ValueError("工具或参数无效")
        user = _required(args, "user_id")
        with self._lock:
            now = monotonic()
            self._expire(now)
            if name == "start_scene":
                skill = _required(args, "skill_id").upper()
                if skill not in self._topics:
                    raise ValueError("仅支持 S3 和 S4")
                return self._start(_Session(user, skill, next(self._topics[skill]), now + self._TTL))

            sid = _required(args, "session_id")
            session = self._sessions.get(sid)
            if session is None or session.user != user:
                raise ValueError("会话不存在或已过期")
            if name == "end_scene":
                del self._sessions[sid]
                return {"tts": "已退出练习。"}
            if name in ("role_turn", "get_hint"):
                if session.status != "active":
                    raise ValueError("练习已经结束")
                if name == "role_turn":
                    result = session.turn(_required(args, "transcript"))
                else:
                    result = {"tts": session.hint}
            else:
                if session.status != "finished":
                    raise ValueError("请先完成练习")
                if name == "retry_scene":
                    if session.retried:
                        raise ValueError("同题只能重练一次")
                    del self._sessions[sid]
                    return self._start(_Session(user, session.skill, session.topic, now + self._TTL, retried=True))
                result = session.review()
            session.expires = now + self._TTL
            return result
