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
    # 统一入口和六个单项包都先完成数据上传告知，避免用户在不知情时进入训练。
    robot_io.speak(DATA_NOTICE)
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


if __name__ == '__main__':
    main()
