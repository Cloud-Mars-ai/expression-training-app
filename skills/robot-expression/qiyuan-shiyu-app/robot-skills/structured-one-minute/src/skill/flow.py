from .clients import McpError
from .router import TrainingExit, SwitchTraining, RETRY, choose
from .advanced import hear_answer, EndRound, FINISH, HINTS, run_local
from .offline import offline_practice


def listen(robot_io, seconds):
    for attempt in range(2):
        if attempt:
            robot_io.speak('刚才没听清，请再说一次。')
        text, _, _ = hear_answer(robot_io, seconds, seconds >= 30)
        if text.strip(' ，。！？!?'):
            return text
    return ''


def practice(robot_io, call, skill, hub=False):
    previous = ''
    retry_card = ''
    review = skill == 'S6'
    if review:
        plan = call('next_review')
        robot_io.speak(plan['recommendation']['reason_tts'])
        if not plan['recommended']:
            return
        robot_io.speak('想现在开始，请摸摸我的头。')
        if not robot_io.wait_touch(15):
            return
        skill = plan['recommended']['skill_id']
        previous = plan['recommended']['task_id']
    for index in range(1 if review else 2):
        task = call('pick_exercise', skill_id=skill, exclude_task_id=previous, card_id=retry_card)
        previous = task['task_id']
        try:
            robot_io.speak(task['voice_prompt'])
            robot_io.sleep(task['prep_seconds'])
            robot_io.speak('请开始。' + FINISH)
            text = listen(robot_io, task['answer_seconds'])
            if text in HINTS:
                robot_io.speak('请根据题目用自己的话回答。' + FINISH)
                text = listen(robot_io, task['answer_seconds'])
                if text in HINTS:
                    text = ''
            if text:
                robot_io.speak('我整理一下，稍等。')
        except Exception:
            # 切换、退出或听写异常时撤销未提交任务。
            try:
                call('cancel_exercise', task_id=previous)
            except McpError:
                pass
            raise
        if not text:
            call('cancel_exercise', task_id=previous)
            return
        result = call('evaluate_attempt', task_id=previous, transcript=text)
        if result.get('status') == 'stopped':
            robot_io.speak(result['tts'])
            return 'stopped'
        if not hub and not review and not index:
            robot_io.arm_touch()
        robot_io.action('cheer')
        robot_io.speak(result['priority_correction_tts'])
        if index == 0:
            robot_io.speak(result['limitations'][0])
        if review or index:
            return
        if hub:
            robot_io.speak('可以说再练一次来重答这题，或说换一题。也可以说切换到加项目名称，或退出。')
            command, _, _ = hear_answer(robot_io, 20, False)
            if choose(command):
                raise SwitchTraining(choose(command))
            if command in RETRY:
                retry_card = task['card_id']
                continue
            if command in ('换一题', '下一题'):
                continue
            return
        robot_io.speak('摸摸我的头，可以换一题再练一次。')
        if not robot_io.wait_touch(30):
            return


def dialogue(robot_io, call, skill):
    scene = call('start_scene', skill_id=skill)
    session = scene['session_id']
    try:
        for attempt in range(2):
            robot_io.speak(scene['tts'] + FINISH)
            for turn in range(5):
                text = listen(robot_io, 45)
                if text in HINTS:
                    robot_io.speak(call('get_hint', session_id=session)['tts'])
                    text = listen(robot_io, 45)
                if not text or text in HINTS:
                    return
                if skill == 'S3' and turn == 0:
                    robot_io.speak('嗯，我想想。')
                reply = call('role_turn', session_id=session, transcript=text)
                if reply['tts']:
                    robot_io.speak(reply['tts'])
                if reply['status'] == 'stopped':
                    return 'stopped'
                if reply['status'] == 'finished':
                    break
            if not attempt:
                robot_io.arm_touch()
            robot_io.speak(call('coach_review', session_id=session)['tts'])
            robot_io.action('cheer')
            if attempt:
                return
            robot_io.speak('想用刚才的场景再试一次，就摸摸我的头。')
            if not robot_io.wait_touch(30):
                return
            scene = call('retry_scene', session_id=session)
            session = scene['session_id']
    finally:
        if session:
            try:
                call('end_scene', session_id=session)
            except McpError:
                pass


def run(robot_io, client, skill, user_id, hub=False):
    def call(name, **args):
        return client.call_tool(name, dict(args, user_id=user_id))

    robot_io.action('greet')
    try:
        if skill in ('S7', 'S8', 'S9', 'S10'):
            result = run_local(robot_io, client, skill, hub)
        elif not client.configured():
            result = offline_practice(robot_io, skill)
        elif skill in ('S3', 'S4'):
            result = dialogue(robot_io, call, skill)
        else:
            result = practice(robot_io, call, skill, hub=hub)
    except EndRound:
        return 'stopped'
    except TrainingExit:
        if hub:
            raise
        result = None
    except SwitchTraining:
        if hub:
            raise
        robot_io.speak('请启动拾语表达教练统一入口来切换训练。')
        result = None
    except McpError as exc:
        message = str(exc)
        if '未配置' in message:
            robot_io.speak('训练服务还没有配置，请联系管理员设置可达的 HTTPS 地址和令牌。')
        elif '需要 HTTPS' in message or '令牌' in message:
            robot_io.speak('训练服务安全配置不完整，请联系管理员检查 HTTPS 地址和令牌。')
        else:
            robot_io.speak('训练服务暂时无法连接，请稍后再试。')
        return 'error'
    if not hub and result != 'stopped':
        robot_io.speak('今天就练到这里，下次见。')
    return result
