import json
import os
import time


class McpError(Exception):
    pass


ROBOT_MODEL_ENV = "QIYUAN_ROBOT_MODEL"
HTTP_TIMEOUT_SECONDS = 10
# 官方《接口调用指南》动作表里没有“点头”，用“招手/打招呼”作为确认提示动作
ANIMATION_IDS = {
    "q1": {"nod": 3001, "greet": 3001, "happy": 3005, "cheer": 3008},
    "t1_biped": {"nod": 1, "greet": 1, "happy": 26, "cheer": 31},
    "t1_quadruped": {"nod": 1, "greet": 1, "happy": 26, "cheer": 26},
}


def _normalize_listen_result(result):
    if result is None or isinstance(result, bool):
        return {"transcript": "", "duration_seconds": None}
    if isinstance(result, str):
        return {"transcript": result, "duration_seconds": None}
    if isinstance(result, dict):
        transcript = result.get("transcript")
        if transcript is None:
            transcript = result.get("text")
        if transcript is None:
            transcript = result.get("query")
        if transcript is None and isinstance(result.get("segments"), list):
            parts = []
            for item in result["segments"]:
                if isinstance(item, dict):
                    parts.append(str(item.get("text") or item.get("transcript") or ""))
                else:
                    parts.append(str(item))
            transcript = "".join(parts)
        duration = result.get("duration_seconds")
        if duration is None:
            duration = result.get("duration")
        return {"transcript": str(transcript or ""), "duration_seconds": duration}
    if isinstance(result, list):
        parts = []
        for item in result:
            if isinstance(item, dict):
                parts.append(str(item.get("text") or item.get("transcript") or ""))
            else:
                parts.append(str(item))
        return {"transcript": "".join(parts), "duration_seconds": None}
    return {"transcript": str(result), "duration_seconds": None}


def _runtime_setting(robot, name, default=""):
    return os.getenv(name, '').strip() or default


class DeviceFailure(Exception):
    """Stop the session rather than recording after a failed prompt."""


class RobotIO(object):
    """Thin wrapper over the injected robot object."""

    def __init__(self, robot, verbose=False):
        self.robot = robot
        self.verbose = verbose
        self.events = []
        self._said = None
        self._touch_armed = False
        self.offer_touch = False
        self._touched = False
        self._motion_warned = False

    def _record(self, kind, **payload):
        entry = {"type": kind}
        entry.update(payload)
        self.events.append(entry)
        if self.verbose and kind not in ('tts', 'tts_failed'):
            logger = getattr(self.robot, "log", None)
            if callable(logger):
                logger("[skill] %s %s" % (kind, json.dumps(payload, ensure_ascii=False)))

    def arm_touch(self):
        self._touch_armed = True
        self._touched = False

    def _sample_touch(self, seconds):
        if not self._touched and self._touch_armed:
            try:
                self._touched = bool(self.robot.wait('touch', seconds))
            except Exception:
                # A missing optional touch event must not interrupt speech.
                pass

    def _audio_idle(self):
        # Only use async TTS when the firmware exposes a recognizable idle state.
        try:
            return self.robot.get_audio_play_state()['state']['value'] == 0
        except Exception:
            return False

    def _feedback_tts(self, text):
        # While asynchronous speech is playing, poll touch without a worker thread.
        if not self.robot.play_tts(text):
            return False
        deadline = time.monotonic() + max(10, len(text) * 0.45 + 5)
        started = False
        while time.monotonic() < deadline:
            before = time.monotonic()
            self._sample_touch(0.12)
            remaining = 0.12 - (time.monotonic() - before)
            if remaining > 0:
                time.sleep(remaining)
            state = self.robot.get_audio_play_state()['state']['value']
            if state == 1:
                started = True
            elif started and state != 1:
                return True
        return False

    def speak(self, text):
        text = str(text or '')
        self._record('tts', text=text)
        sync = getattr(self.robot, 'play_tts_sync', None)
        play = getattr(self.robot, 'play_tts', None)
        try:
            if (self._touch_armed and callable(play) and callable(getattr(self.robot, 'wait', None))
                    and self._audio_idle()):
                ok = self._feedback_tts(text)
            elif callable(sync):
                ok = sync(text)
                if ok and self._touch_armed and callable(getattr(self.robot, 'wait', None)):
                    self._sample_touch(0.05)
            elif callable(play):
                ok = play(text) and self.robot.wait('tts_done', max(10, len(text) * 0.45 + 5))
            else:
                ok = False
        except Exception as exc:
            raise DeviceFailure('播报接口失败') from exc
        if not ok:
            self._record('tts_failed')
            raise DeviceFailure('播报失败')
        self._said = time.monotonic()
        return True

    def before_listen(self):
        if self._said is not None:
            gap = 0.8 - (time.monotonic() - self._said)
            if gap > 0:
                time.sleep(gap)
            self._said = None

    def _t1_form(self):
        getter = getattr(self.robot, "get_t1_robot_form", None)
        if callable(getter):
            try:
                form = getter()
            except Exception:
                form = None
            if isinstance(form, str):
                value = form.strip().lower()
                if value in ("biped", "quadruped"):
                    return value
        return None

    def _animation_candidates(self, name):
        form = self._t1_form()
        model = _runtime_setting(self.robot, ROBOT_MODEL_ENV).lower()
        if form:
            model = 't1_' + form
        elif model != 'q1':
            return []
        number = ANIMATION_IDS[model].get(name)
        return [number] if number else []

    def _safe_to_move(self):
        # Motion is opt-in. Unknown state, unsupported sensors and failures all veto it.
        if _runtime_setting(self.robot, 'QIYUAN_ALLOW_MOTION') != '1':
            return False
        try:
            return self.robot.is_charging() is False and self.robot.is_held() is False
        except Exception:
            return False

    def action(self, name):
        fn = getattr(self.robot, 'play_animation', None)
        if not callable(fn) or not callable(getattr(self.robot, 'wait', None)) or not self._safe_to_move():
            return
        candidates = self._animation_candidates(name)
        if not candidates:
            return
        if not self._motion_warned:
            self.speak('机器人即将做动作，请大家退开，保持周围空旷。')
            self._motion_warned = True
        if not self._safe_to_move():
            return
        self._record('action', name=name)
        try:
            fn(candidates[0], False)
        except Exception:
            # A timeout does not mean the firmware cancelled a queued motion.
            pass
        try:
            idle = self.robot.wait('motion_idle', 15)
        except Exception as exc:
            raise DeviceFailure('无法确认动作已完成') from exc
        if not idle:
            raise DeviceFailure('动作仍可能在执行')

    def listen(self, timeout):
        try:
            return self._listen(timeout)
        except Exception as exc:
            self.speak('听写暂时不可用，本轮中止。')
            raise DeviceFailure('ASR 失败') from exc

    def _listen(self, timeout):
        self.before_listen()
        self._record('listen', timeout=timeout)
        empty = _normalize_listen_result(None)
        wait = getattr(self.robot, 'wait', None)
        get_asr = getattr(self.robot, 'get_asr_result', None)
        deadline = time.monotonic() + timeout
        remaining = timeout
        while remaining > 0:
            if callable(wait) and callable(get_asr):
                heard = wait('asr_heard', remaining)
                if not heard:
                    return empty
                raw = heard if isinstance(heard, (dict, str, list)) else None
                result = _normalize_listen_result(raw)
                if result['transcript'] in ('', 'asr_heard') and not (
                        isinstance(raw, dict) and any(k in raw for k in ('text', 'transcript', 'segments', 'query'))):
                    result = _normalize_listen_result(get_asr())
            else:
                return _normalize_listen_result(self.robot.listen(timeout))
            if result['transcript'].strip():
                return result
            remaining = deadline - time.monotonic()
        return empty

    def sleep(self, seconds):
        if seconds <= 0:
            return
        if self.robot is not None and hasattr(self.robot, "wait"):
            try:
                self.robot.wait("time", seconds)
                return
            except (TypeError, ValueError):
                pass
        time.sleep(seconds)

    def wait_touch(self, timeout):
        self._touch_armed = False
        if self._touched:
            self._touched = False
            return True
        self._record("wait_touch", timeout=timeout)
        if self.robot is None:
            return False
        if hasattr(self.robot, "wait"):
            try:
                return bool(self.robot.wait("touch", timeout))
            except (TypeError, ValueError):
                return False
        if hasattr(self.robot, "wait_touch"):
            return bool(self.robot.wait_touch(timeout))
        return False


def _split_endpoint(url):
    text = str(url or "").strip()
    scheme, marker, rest = text.partition("://")
    host = rest.split("/", 1)[0].split("@")[-1].split(":", 1)[0].lower() if marker else ""
    return scheme.lower(), host


def _decode_http_response(response):
    # 兼容 SDK 可能返回的 (status, headers, body)、字典、响应对象和原始文本。
    if isinstance(response, tuple):
        if response and isinstance(response[0], int) and response[0] >= 400:
            raise McpError("MCP HTTP %s" % response[0])
        response = response[-1] if response else None
    status = getattr(response, "status_code", None)
    if status is not None and int(status or 0) >= 400:
        raise McpError("MCP HTTP %s" % status)
    if hasattr(response, "json") and callable(response.json):
        try:
            return response.json()
        except Exception:
            pass
    if not isinstance(response, (dict, str, bytes)):
        text = getattr(response, "text", None)
        if text is not None:
            response = text
        else:
            content = getattr(response, "content", None)
            if content is not None:
                response = content
    if isinstance(response, bytes):
        response = response.decode("utf-8")
    if isinstance(response, dict):
        if (('ok' in response and not response['ok']) or
                ('status_code' in response and not 200 <= int(response['status_code'] or 0) < 300)):
            raise McpError('MCP HTTP %s' % response.get('status_code', 'failed'))
        if "body" in response:
            response = response["body"]
        elif "text" in response and not ("result" in response or "error" in response):
            response = response["text"]
        elif "data" in response and not ("result" in response or "error" in response):
            response = response["data"]
    if isinstance(response, bytes):
        response = response.decode("utf-8")
    if isinstance(response, str):
        text = response.strip()
        if not text:
            return None
        # 某些 streamable HTTP 实现会返回 SSE；取最后一条 data 消息。
        if "data:" in text and not text.startswith("{"):
            data_lines = [line[5:].strip() for line in text.splitlines() if line.startswith("data:")]
            if data_lines:
                text = data_lines[-1]
        try:
            return json.loads(text)
        except ValueError as exc:
            raise McpError("MCP returned invalid JSON") from exc
    return response


class McpHttpClient(object):
    def __init__(self, url, token=None, robot=None):
        self.url = str(url or "").strip()
        self.token = str(token or "").strip()
        self.robot = robot
        self.timeout = HTTP_TIMEOUT_SECONDS
        self._id = 0

    def _next_id(self):
        self._id += 1
        return self._id

    def _http_post(self, data, headers):
        post = getattr(self.robot, "http_post", None)
        if not callable(post):
            raise McpError("机器人运行环境不支持 http_post")
        try:
            return post(self.url, headers=headers, body=data.decode('utf-8'))
        except Exception as exc:
            raise McpError('训练服务请求失败') from exc

    def configured(self):
        scheme, host = _split_endpoint(self.url)
        return bool(host and self.token and callable(getattr(self.robot, 'http_post', None)) and
                    (scheme == 'https' or (scheme == 'http' and host in ('127.0.0.1', 'localhost'))))

    def _post(self, payload):
        scheme, host = _split_endpoint(self.url)
        if not self.url or not host or scheme not in ("http", "https"):
            raise McpError("训练服务未配置，请配置 QIYUAN_MCP_URL")
        if host not in ("localhost", "127.0.0.1", "::1") and (scheme != "https" or not self.token):
            raise McpError("远程训练服务需要 HTTPS 和令牌")
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        headers = {
            "content-type": "application/json; charset=utf-8",
            "accept": "application/json, text/event-stream",
        }
        if self.token:
            headers["authorization"] = "Bearer " + self.token
        try:
            response = _decode_http_response(self._http_post(data, headers))
        except (ValueError, TypeError) as exc:
            raise McpError("训练服务响应无效") from exc
        if response is None:
            return None
        if isinstance(response, dict) and response.get("error"):
            error = response["error"]
            raise McpError(error.get("message") if isinstance(error, dict) else str(error))
        result = response.get("result") if isinstance(response, dict) else None
        if result is None:
            return None
        content = result.get("content") or []
        parsed = None
        for item in content:
            if isinstance(item, dict) and item.get("type") == "text":
                text = item.get("text") or ""
                try:
                    parsed = json.loads(text)
                except ValueError:
                    parsed = text
                break
        if parsed is None and isinstance(result.get("structuredContent"), dict):
            parsed = result["structuredContent"]
        if result.get("isError"):
            message = parsed.get("message") if isinstance(parsed, dict) else str(parsed)
            raise McpError(message or "MCP tool returned an error")
        return parsed

    def call_tool(self, name, arguments=None):
        response = self._post({
            "jsonrpc": "2.0",
            "id": self._next_id(),
            "method": "tools/call",
            "params": {"name": name, "arguments": arguments or {}},
        })
        if not isinstance(response, dict):
            raise McpError("MCP returned no structured result")
        return response


def build_mcp_client(robot=None):
    return McpHttpClient(
        _runtime_setting(robot, "QIYUAN_MCP_URL", ""),
        _runtime_setting(robot, "QIYUAN_MCP_TOKEN", ""),
        robot=robot,
    )
