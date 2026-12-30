import uuid

from skill.clients import RobotIO, DeviceFailure, _runtime_setting, build_mcp_client
from skill.flow import run
from skill.router import TrainingExit, SwitchTraining, register_learner_id, run_hub
from skill import SKILL_ID


def main():
    robot_io = RobotIO(robot)
    client = build_mcp_client(robot)
    online = client.configured() and SKILL_ID not in ('S7', 'S8', 'S9', 'S10')
    notice = '本机练习，不向拾语上传原话或录音。可说退出。'
    if online:
        notice = '训练转写发给拾语，不上传录音。不同意请说退出。'
        if SKILL_ID == 'HUB':
            notice = '讲解、观点和演讲在本机，其他项目转写发给拾语，不传录音。'
    try:
        robot_io.speak(notice)
        configured = _runtime_setting(robot, 'QIYUAN_USER_ID') if online else ''
        user = configured or 'guest-' + uuid.uuid4().hex[:20]
        if SKILL_ID == 'HUB':
            run_hub(robot_io, client, user, globals().get('initial_utterance', ''), bool(configured))
            return
        if online and SKILL_ID == 'S6' and not configured:
            robot_io.speak('复习需要练习者标识。请说一个昵称或编号，只发送匿名摘要。')
            user = register_learner_id(robot_io)
            if not user:
                robot_io.speak('没有完成登记，已结束本次复习。')
                return
        run(robot_io, client, SKILL_ID, user)
    except (TrainingExit, SwitchTraining):
        return
    except DeviceFailure:
        return


if 'robot' in globals():
    main()
