#!/usr/bin/env python3
"""仿真 OpenCode 运行时（演示夹具）。

只用于 demo：Hermes 侧全部是真代码，OpenCode 侧与模型侧是本文件模拟的。
行为逐条对齐 app/opencode.py 的实测契约，并刻意保留两条真实缺陷形状：

  * A-4  GET /session/{id}/diff 不带 messageID 时返回 []（MOCK_STRICT_A4=false 可放开）
  * N-1  场景 n1_hang：prompt 受理并给出 admittedSeq，但事件流永不产出

环境变量：
  OPENCODE_SERVER_PASSWORD  必填，Basic Auth 口令（用户名固定 opencode）
  MOCK_SCENARIO             normal | slow | error | n1_hang | no_change
  MOCK_STRICT_A4            true | false（默认 true）
  MOCK_VCS                  git | none（影响 GET /path 的 worktree 读数）
"""

from __future__ import annotations

import json
import os
import queue
import sys
import threading
import time
import uuid
from collections import deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

PASSWORD = os.environ.get("OPENCODE_SERVER_PASSWORD", "")
STATE = {
    "scenario": os.environ.get("MOCK_SCENARIO", "normal"),
    "strict_a4": os.environ.get("MOCK_STRICT_A4", "true").lower() != "false",
    "vcs": os.environ.get("MOCK_VCS", "none"),
}
DELAYS = {"normal": 0.05, "slow": 0.6, "error": 0.2, "n1_hang": 0.0, "no_change": 0.05}

LOCK = threading.Lock()
SESSIONS: dict[str, dict] = {}
MESSAGES: dict[str, list[dict]] = {}
CHANGES: dict[str, list[dict]] = {}
# 真实 OpenCode 的 diff 是按 messageID 归属到某一轮的，这里同形：(session, 用户消息 id) → 该轮改动
CHANGES_BY_MSG: dict[tuple[str, str], list[dict]] = {}
SUBSCRIBERS: list[queue.Queue] = []
REQUESTS: deque[dict] = deque(maxlen=300)
COUNTERS = {"prompts": 0, "turns_completed": 0, "interrupts": 0, "admitted_seq": 0}


def log_request(entry: dict) -> None:
    with LOCK:
        REQUESTS.append(entry)


def publish(event_type: str, properties: dict) -> None:
    frame = json.dumps(
        {"directory": "/workspace", "payload": {"type": event_type, "properties": properties}},
        ensure_ascii=False,
    )
    with LOCK:
        targets = list(SUBSCRIBERS)
    for sink in targets:
        try:
            sink.put_nowait(frame)
        except queue.Full:
            pass


def new_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:32]}"


def compose_answer(prompt: str) -> list[str]:
    text = (
        f"（仿真回复）Hermes 把这条任务派到了 OpenCode 运行时。原始请求前 40 字：{prompt[:40]!r}。"
        "这段文字由 mock 逐块推送，用来验证 token 增量能否穿过 Celery worker 落到 tasks.result。"
    )
    return [text[i : i + 24] for i in range(0, len(text), 24)]


def run_turn(session_id: str, prompt_id: str, prompt_text: str, scenario: str) -> None:
    assistant_id = new_id("msg")
    delay = DELAYS.get(scenario, 0.05)
    base = {"sessionID": session_id}

    def updated(completed_at: float | None) -> None:
        info = {"id": assistant_id, "role": "assistant", "parentID": prompt_id}
        created = time.time()
        info["time"] = {"created": created} if completed_at is None else {"created": created, "completed": completed_at}
        info["tokens"] = {"input": 128, "output": 64, "reasoning": 0}
        info["cost"] = 0.0042
        publish("message.updated", {**base, "info": info})

    if scenario == "error":
        time.sleep(delay)
        publish(
            "session.error",
            {**base, "error": {"name": "UnknownError", "data": {"message": "mock: provider returned 500"}}},
        )
        return

    if scenario == "n1_hang":
        return

    time.sleep(delay)
    updated(None)
    chunks = compose_answer(prompt_text)
    for chunk in chunks:
        time.sleep(delay)
        publish("message.part.delta", {**base, "messageID": assistant_id, "field": "text", "delta": chunk})
    time.sleep(delay)
    now = time.time()
    updated(now)
    with LOCK:
        MESSAGES.setdefault(session_id, []).append(
            {
                "info": {
                    "id": assistant_id,
                    "role": "assistant",
                    "parentID": prompt_id,
                    "time": {"created": now - 1, "completed": now},
                    "tokens": {"input": 128, "output": 64},
                    "cost": 0.0042,
                },
                "parts": [{"type": "text", "text": "".join(chunks)}],
            }
        )
        if scenario != "no_change":
            turn = COUNTERS["turns_completed"] + 1
            item = {
                "file": f"demo/turn-{turn}.txt",
                "patch": f"Index: demo/turn-{turn}.txt\n=== file diff\n@@ -0,0 +1,2 @@\n+created by mock turn {turn}\n+prompt sha8={hashlib_sha8(prompt_text)}\n",
            }
            CHANGES.setdefault(session_id, []).append(item)
            CHANGES_BY_MSG.setdefault((session_id, prompt_id), []).append(item)
            COUNTERS["turns_completed"] = turn
    publish("session.idle", base)


def hashlib_sha8(value: str) -> str:
    import hashlib

    return hashlib.sha256(value.encode("utf-8")).hexdigest()[:8]


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "mock-opencode/1.19.6"

    def log_message(self, fmt: str, *args) -> None:  # noqa: A003 - stdlib hook
        return

    # ---- plumbing -------------------------------------------------------
    def authorized(self) -> bool:
        header = self.headers.get("Authorization", "")
        if not header.lower().startswith("basic "):
            return False
        import base64

        try:
            decoded = base64.b64decode(header[6:].strip()).decode("utf-8")
        except Exception:  # noqa: BLE001 - malformed header is simply unauthorized
            return False
        user, _, secret = decoded.partition(":")
        return user == "opencode" and secret == PASSWORD

    def send_json(self, status: int, payload) -> None:
        body = b"" if status == 204 else json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        if status != 204:
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
        # 演示台允许页面直读仿真端，缺了这行浏览器只会抛 "Failed to fetch"，看不到真实状态码
        self.send_header("Access-Control-Allow-Origin", "*")
        if status == 401:
            self.send_header("WWW-Authenticate", 'Basic realm="opencode"')
        self.end_headers()
        if body:
            self.wfile.write(body)

    def read_body(self) -> dict:
        length = int(self.headers.get("Content-Length") or 0)
        if not length:
            return {}
        raw = self.rfile.read(length)
        try:
            parsed = json.loads(raw.decode("utf-8"))
        except (json.JSONDecodeError, UnicodeDecodeError):
            return {}
        return parsed if isinstance(parsed, dict) else {}

    def note(self, status: int, detail: str = "") -> None:
        log_request(
            {
                "ts": round(time.time(), 3),
                "method": self.command,
                "path": self.path,
                "status": status,
                "detail": detail[:120],
            }
        )

    # ---- verbs ----------------------------------------------------------
    def do_OPTIONS(self) -> None:  # noqa: N802 - stdlib hook
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, PUT, DELETE")
        self.send_header("Access-Control-Allow-Headers", "Authorization, Content-Type")
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_GET(self) -> None:
        route = urlparse(self.path)
        parts = [p for p in route.path.split("/") if p]
        query = parse_qs(route.query)

        if parts[:1] == ["__mock"]:
            return self.control_get(route.path, query)
        if not self.authorized():
            self.note(401, "basic auth")
            return self.send_json(401, {"error": "Unauthorized"})

        if route.path == "/global/event":
            return self.event_stream()
        if route.path == "/path":
            with LOCK:
                vcs = STATE["vcs"]
            self.note(200, f"vcs={vcs}")
            return self.send_json(200, {"directory": "/workspace", "worktree": "/workspace" if vcs == "git" else "/"})
        if route.path == "/api/session":
            with LOCK:
                listed = list(SESSIONS.values())
            self.note(200, f"{len(listed)} sessions")
            return self.send_json(200, {"data": listed})
        if parts[:2] == ["api", "session"] and len(parts) == 3:
            with LOCK:
                session = SESSIONS.get(parts[2])
            if session is None:
                self.note(404, "unknown session")
                return self.send_json(404, {"error": "session not found"})
            self.note(200, parts[2][:12])
            return self.send_json(200, {"data": session})
        if parts[:2] == ["api", "session"] and len(parts) == 4 and parts[3] == "message":
            with LOCK:
                items = list(MESSAGES.get(parts[2], []))
            if query.get("order", ["desc"])[0] == "desc":
                items = list(reversed(items))
            self.note(200, f"{len(items)} messages")
            return self.send_json(200, items)
        if len(parts) == 3 and parts[0] == "session" and parts[2] == "diff":
            self.note(200, f"diff messageID={'y' if query.get('messageID') else 'n'}")
            return self.diff_response(parts[1], query)
        self.note(404, "unhandled GET")
        return self.send_json(404, {"error": "not found", "path": route.path})

    def do_POST(self) -> None:
        route = urlparse(self.path)
        parts = [p for p in route.path.split("/") if p]
        body = self.read_body()

        if parts[:1] == ["__mock"]:
            return self.control_post(route.path, body)
        if not self.authorized():
            self.note(401, "basic auth")
            return self.send_json(401, {"error": "Unauthorized"})

        if route.path == "/api/session":
            session_id = body.get("id") or new_id("ses")
            location = body.get("location") if isinstance(body.get("location"), dict) else {}
            with LOCK:
                SESSIONS[session_id] = {
                    "id": session_id,
                    "title": body.get("title"),
                    "location": location,
                    "model": body.get("model"),
                    "projectID": "prj_mock00000000",
                    "time": {"created": time.time()},
                }
                MESSAGES.setdefault(session_id, [])
                CHANGES.setdefault(session_id, [])
            self.note(200, f"dir={location.get('directory')}")
            return self.send_json(200, {"data": SESSIONS[session_id]})

        if len(parts) == 4 and parts[:2] == ["api", "session"] and parts[3] == "prompt":
            session_id = parts[2]
            prompt_id = body.get("id") or new_id("msg")
            prompt = body.get("prompt") if isinstance(body.get("prompt"), dict) else {}
            text = str(prompt.get("text") or "")
            with LOCK:
                scenario = STATE["scenario"]
                COUNTERS["admitted_seq"] += 1
                COUNTERS["prompts"] += 1
                seq = COUNTERS["admitted_seq"]
                MESSAGES.setdefault(session_id, []).append(
                    {
                        "info": {
                            "id": prompt_id,
                            "role": "user",
                            "time": {"created": time.time()},
                        },
                        "parts": [{"type": "text", "text": text}],
                    }
                )
            threading.Thread(
                target=run_turn, args=(session_id, prompt_id, text, scenario), daemon=True
            ).start()
            self.note(200, f"seq={seq} scenario={scenario}")
            return self.send_json(200, {"data": {"admittedSeq": seq, "messageID": prompt_id}})

        if len(parts) == 4 and parts[:2] == ["api", "session"] and parts[3] == "interrupt":
            with LOCK:
                COUNTERS["interrupts"] += 1
            self.note(204, parts[2][:12])
            return self.send_json(204, None)

        self.note(404, "unhandled POST")
        return self.send_json(404, {"error": "not found", "path": route.path})

    def do_PUT(self) -> None:
        return self.do_POST()

    def do_DELETE(self) -> None:
        route = urlparse(self.path)
        if [p for p in route.path.split("/") if p][:1] == ["__mock"]:
            with LOCK:
                MESSAGES.clear()
                CHANGES.clear()
                CHANGES_BY_MSG.clear()
                REQUESTS.clear()
            self.note(200, "reset")
            return self.send_json(200, {"reset": True})
        return self.send_json(404, {"error": "not found"})

    # ---- diff (A-4 复现) -------------------------------------------------
    def diff_response(self, session_id: str, query: dict) -> None:
        message_id = (query.get("messageID") or [""])[0]
        with LOCK:
            items = list(
                CHANGES_BY_MSG.get((session_id, message_id), [])
                if message_id
                else CHANGES.get(session_id, [])
            )
            user_ids = {
                m["info"]["id"]
                for m in MESSAGES.get(session_id, [])
                if m.get("info", {}).get("role") == "user"
            }
        strict = STATE["strict_a4"]
        if strict and not message_id:
            return self.send_json(200, [])
        if message_id and message_id not in user_ids:
            return self.send_json(200, [])
        return self.send_json(200, items)

    # ---- SSE ------------------------------------------------------------
    def event_stream(self) -> None:
        sink: queue.Queue = queue.Queue(maxsize=512)
        with LOCK:
            SUBSCRIBERS.append(sink)
        self.note(200, "event stream open")
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Connection", "close")
        self.end_headers()
        self.close_connection = True
        last_beat = time.monotonic()
        try:
            self.wfile.write(b'data: {"payload":{"type":"server.connected","properties":{}}}\n\n')
            self.wfile.flush()
            while True:
                try:
                    frame = sink.get(timeout=1.0)
                except queue.Empty:
                    if time.monotonic() - last_beat > 15:
                        last_beat = time.monotonic()
                        self.wfile.write(b": keep-alive\n\n")
                        self.wfile.flush()
                    continue
                self.wfile.write(f"data: {frame}\n\n".encode("utf-8"))
                self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError, OSError):
            pass
        finally:
            with LOCK:
                if sink in SUBSCRIBERS:
                    SUBSCRIBERS.remove(sink)
            self.note(200, "event stream closed")

    # ---- control plane (no auth, CORS-open, demo only) -------------------
    def control_get(self, path: str, query: dict) -> None:
        if path.endswith("/state"):
            with LOCK:
                payload = {
                    "state": dict(STATE),
                    "counters": dict(COUNTERS),
                    "sessions": len(SESSIONS),
                    "subscribers": len(SUBSCRIBERS),
                }
        else:
            with LOCK:
                payload = {
                    "requests": list(REQUESTS)[::-1][: int(query.get("limit", ["40"])[0])],
                    "counters": dict(COUNTERS),
                    "changes": {k: len(v) for k, v in CHANGES.items()},
                    "messages": {k: len(v) for k, v in MESSAGES.items()},
                }
        self.note(200, "control")
        return self.send_json(200, payload)

    def control_post(self, path: str, body: dict) -> None:
        if path.endswith("/state"):
            for key in ("scenario", "vcs"):
                if isinstance(body.get(key), str):
                    STATE[key] = body[key]
            if isinstance(body.get("strict_a4"), bool):
                STATE["strict_a4"] = body["strict_a4"]
        self.note(200, f"control set {sorted(body)}")
        with LOCK:
            payload = {"state": dict(STATE), "counters": dict(COUNTERS)}
        return self.send_json(200, payload)


def main() -> None:
    if not PASSWORD:
        raise SystemExit("OPENCODE_SERVER_PASSWORD is not set; refusing to start an unauthenticated mock")
    port = int(os.environ.get("PORT") or (sys.argv[1] if len(sys.argv) > 1 else 4096))
    print(f"mock-opencode listening on :{port} scenario={STATE['scenario']} strict_a4={STATE['strict_a4']}", flush=True)
    ThreadingHTTPServer(("0.0.0.0", port), Handler).serve_forever()


if __name__ == "__main__":
    main()
