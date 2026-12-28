import hashlib
import os

from skill.clients import RobotIO, _runtime_setting, build_mcp_client
from skill.flow import run
from skill.router import TrainingExit, register_learner_id, run_hub
from skill import SKILL_ID


DATA_NOTICE = '本次训练会将语音转写文字发送到拾语训练服务，用于出题和反馈，不上传录音。不同意上传可以说退出。'


def _configured_user(robot):
    return _runtime_setting(robot, 'QIYUAN_USER_ID', '').strip()


def _write_log(message):
    logger = globals().get('log')
    if callable(logger):
        logger(message)


def main():
    robot_io = RobotIO(robot)
    local = SKILL_ID in ('S7', 'S8', 'S9', 'S10')
    notice = DATA_NOTICE
    if local:
        notice = '本项在本机分析转写，不向拾语上传原话或录音。可以说退出。'
    elif SKILL_ID == 'HUB':
        notice = '讲解、观点和演讲在本机分析。其他项目会将转写文字发送给拾语，不上传录音。可以说退出。'
    if robot_io.speak(notice) is False:
        return
    if local:
        client = build_mcp_client(robot) if SKILL_ID == 'S10' else None
        run(robot_io, client, SKILL_ID, '')
        return
    configured = _configured_user(robot)
    user = configured
    try:
        if not user and SKILL_ID == 'S6':
            robot_io.speak('复习需要练习者标识。请说一个你愿意重复使用的昵称或编号，系统只保存它的匿名摘要。')
            user = register_learner_id(robot_io)
            if not user:
                robot_io.speak('没有完成登记，已结束本次复习。')
                return
        if not user:
            user = 'guest-' + hashlib.sha256(os.urandom(16)).hexdigest()[:20]
        _write_log('启动训练 ' + SKILL_ID)
        client = build_mcp_client(robot)
        if SKILL_ID == 'HUB':
            run_hub(robot_io, client, user, globals().get('initial_utterance', ''),
                    stable_user=bool(configured))
            return
        run(robot_io, client, SKILL_ID, user)
    except TrainingExit:
        robot_io.speak('已退出本次训练。')


if __name__ == '__main__' or 'robot' in globals():
    main()
