import argparse
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / 'robot-skills' / 'structured-one-minute' / 'src'))
sys.path.insert(0, str(ROOT / 'cloud'))
from skill.clients import RobotIO, build_mcp_client
from skill.flow import run
from skill.router import run_hub


class ConsoleRobot:
    def play_tts_sync(self, text: str) -> bool:
        print('机器人  ' + text)
        return True

    def wait(self, event: str, timeout: float) -> bool:
        if event == 'touch':
            if timeout < 1:
                return False
            return input('模拟摸头请按 y 后回车，直接回车结束  ').strip().lower() == 'y'
        if event == 'asr_heard':
            self.text = input(f'你的回答（模拟 {timeout} 秒）  ')
            return bool(self.text)
        return True

    def get_asr_result(self) -> dict:
        return {'text': self.text}

    def http_post(self, url, params=None, headers=None, body=None):
        import httpx
        response = httpx.post(url, content=body, headers=headers, timeout=10)
        return {'status_code': response.status_code, 'body': response.text}


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('skill', nargs='?', default='HUB', choices=['HUB', 'S1', 'S2', 'S3', 'S4', 'S5', 'S6', 'S7', 'S8', 'S9', 'S10'])
    args = parser.parse_args()
    user = os.getenv('QIYUAN_USER_ID', '').strip()
    if not user:
        from uuid import uuid4
        user = 'guest-' + uuid4().hex
    robot = ConsoleRobot()
    if args.skill == 'HUB':
        run_hub(RobotIO(robot), build_mcp_client(robot), user,
                stable_user=bool(os.getenv('QIYUAN_USER_ID', '').strip()))
    elif args.skill == 'S6' and user.startswith('guest-'):
        print('个人复习会在机器人上提示用昵称或编号登记。')
        run(RobotIO(robot), build_mcp_client(robot), args.skill, user)
    else:
        run(RobotIO(robot), build_mcp_client(robot), args.skill, user)
