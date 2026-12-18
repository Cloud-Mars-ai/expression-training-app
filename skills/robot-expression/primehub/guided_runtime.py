"""Shared runtime embedded in every guided PrimeHub package."""

WAIT_SECONDS = 120


def run(robot, log, title, steps):
    def speak(text):
        if not robot.play_tts_sync(text):
            log("yanxu: tts-failed")
            return False
        return True

    if not speak(title + "。这是引导自练，不采集回答，也不评分。触摸开始；每次最多等两分钟。"):
        return "tts-failed"
    for text in (*steps, "本轮自练结束。"):
        if not robot.wait("touch", WAIT_SECONDS):
            log("yanxu: touch-timeout")
            return "touch-timeout"
        if not speak(text):
            return "tts-failed"
    log("yanxu: guided-complete")
    return "guided-complete"
