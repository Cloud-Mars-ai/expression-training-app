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
    value = os.getenv(name, "").strip()
    if value:
        return value
    if robot is None:
        return default
    for getter_name in ("get_skill_config", "get_config"):
        getter = getattr(robot, getter_name, None)
        if callable(getter):
            try:
                config = getter()
            except TypeError:
                try:
                    config = getter(name)
                    if isinstance(config, str) and config.strip():
                        return config.strip()
                except Exception:
                    config = None
            except Exception:
                config = None
            if isinstance(config, dict) and str(config.get(name, "")).strip():
                return str(config[name]).strip()
    config = getattr(robot, "skill_config", None)
    if isinstance(config, dict) and str(config.get(name, "")).strip():
        return str(config[name]).strip()
    return default


class RobotIO(object):
    """Thin wrapper over the injected robot object."""

    def __init__(self, robot, verbose=False):
        self.robot = robot
        self.verbose = verbose
        self.events = []

    def _record(self, kind, **payload):
        entry = {"type": kind}
        entry.update(payload)
        self.events.append(entry)
        if self.verbose:
            logger = getattr(self.robot, "log", None)
            if callable(logger):
                logger("[skill] %s %s" % (kind, json.dumps(payload, ensure_ascii=False)))

    def _wait_tts(self, text):
        poll = getattr(self.robot, "get_audio_play_state", None)
        if not callable(poll):
            time.sleep(max(len(text) * 0.2, 0.5))
            return
        deadline = time.time() + max(len(text) * 0.35, 3.0) + 8.0
        time.sleep(0.3)
        while time.time() < deadline:
            try:
                state = poll()
            except Exception:
                return
            value = (state or {}).get("state", {}).get("value")
            if value == 1:
                break
            time.sleep(0.12)
        while time.time() < deadline:
            try:
                state = poll()
            except Exception:
                return
            value = (state or {}).get("state", {}).get("value")
            if value != 1:
                break
            time.sleep(0.12)

    def speak(self, text):
        text = str(text or "")
        self._record("tts", text=text)
        if self.robot is None:
            return
        sync_fn = getattr(self.robot, "play_tts_sync", None)
        if callable(sync_fn):
            try:
                ok = sync_fn(text)
            except TypeError:
                ok = sync_fn(text, 6, True, 60.0)
            if ok is False:
                self._record("tts_failed", text=text)
                return False
            return True
        play_fn = getattr(self.robot, "play_tts", None)
        if callable(play_fn):
            ok = play_fn(text)
            if ok is False:
                self._record("tts_failed", text=text)
                return False
            wait_fn = getattr(self.robot, "wait", None)
            if callable(wait_fn):
                try:
                    wait_fn("tts_done", max(len(text) * 0.35 + 5.0, 10.0))
                    return
                except (TypeError, ValueError):
                    pass
            self._wait_tts(text)
            return True
        return False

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
        if isinstance(name, int):
            return [name]
        text = str(name or "")
        if text.isdigit():
            return [int(text)]
        form = self._t1_form()
        env_model = _runtime_setting(self.robot, ROBOT_MODEL_ENV).lower()
        if env_model == "q1":
            model = "q1"
        elif env_model == "t1":
            model = "t1_quadruped" if form == "quadruped" else "t1_biped"
        elif form == "quadruped":
            model = "t1_quadruped"
        elif form == "biped":
            model = "t1_biped"
        else:
            model = "q1"
        primary_table = ANIMATION_IDS[model]
        return [primary_table.get(text, primary_table["nod"])]

    def _play_animation_once(self, fn, anim_id):
        try:
            return fn(anim_id, False)
        except TypeError:
            return fn(anim_id)

    def action(self, name):
        self._record("action", name=name)
        if self.robot is None:
            return
        for attr in ("play_animation", "play_animation_sync"):
            fn = getattr(self.robot, attr, None)
            if callable(fn):
                for anim_id in self._animation_candidates(name):
                    try:
                        result = self._play_animation_once(fn, anim_id)
                    except Exception:
                        result = False
                    if result is not False:
                        return
        play_action = getattr(self.robot, "play_action", None)
        play_preset = getattr(self.robot, "play_preset_motion", None)
        for fallback in (play_action, play_preset):
            if callable(fallback):
                try:
                    if fallback(name) is not False:
                        return
                except Exception:
                    continue

    def listen(self, timeout):
        self._record("listen", timeout=timeout)
        empty = {"transcript": "", "duration_seconds": None}
        if self.robot is None:
            return empty
        wait_fn = getattr(self.robot, "wait", None)
        get_asr = getattr(self.robot, "get_asr_result", None)
        if callable(wait_fn) and callable(get_asr):
            try:
                heard = wait_fn("asr_heard", timeout)
            except (TypeError, ValueError):
                return empty
            if isinstance(heard, (dict, str, list)):
                normalized = _normalize_listen_result(heard)
                if normalized['transcript'] and normalized['transcript'] != 'asr_heard':
                    return normalized
            if not heard:
                return empty
            try:
                result = get_asr()
            except Exception:
                result = None
            return _normalize_listen_result(result)
        listen_fn = getattr(self.robot, "listen", None)
        if callable(listen_fn):
            try:
                result = listen_fn(timeout=timeout)
            except TypeError:
                result = listen_fn(timeout)
            return _normalize_listen_result(result)
        if callable(wait_fn):
            try:
                result = wait_fn("asr", timeout)
            except TypeError:
                return empty
            if result is True and callable(get_asr):
                try:
                    result = get_asr()
                except Exception:
                    result = None
            return _normalize_listen_result(result)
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
        if "status_code" in response and int(response.get("status_code") or 0) >= 400:
            raise McpError("MCP HTTP %s" % response["status_code"])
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
        # 资料包未给出 http_post 的参数签名。兼容常见 SDK 形态，且每次尝试固定 10 秒。
        # 只有 TypeError 才会尝试下一种签名；网络错误会直接保留，避免重复发送请求。
        attempts = (
            ((self.url, data, headers, HTTP_TIMEOUT_SECONDS), {}),
            ((self.url, headers, data, HTTP_TIMEOUT_SECONDS), {}),
            ((self.url,), {"body": data, "headers": headers, "timeout": HTTP_TIMEOUT_SECONDS}),
            ((self.url,), {"data": data, "headers": headers, "timeout": HTTP_TIMEOUT_SECONDS}),
            ((self.url, data.decode("utf-8"), headers, HTTP_TIMEOUT_SECONDS), {}),
            ((self.url,), {"body": data.decode("utf-8"), "headers": headers, "timeout": HTTP_TIMEOUT_SECONDS}),
        )
        last_error = None
        for args, kwargs in attempts:
            try:
                return post(*args, **kwargs)
            except TypeError as exc:
                last_error = exc
            except Exception as exc:
                raise McpError("训练服务请求失败") from exc
        raise McpError("机器人 http_post 接口参数不匹配: %s" % last_error)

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
