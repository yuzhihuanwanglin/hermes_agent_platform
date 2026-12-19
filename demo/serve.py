#!/usr/bin/env python3
"""演示页静态服务器。

只 serve demo/web，不代理后端（跨域由 demo 栈的 CORS_ALLOWED_ORIGINS 放开）。
额外做一件事：若同目录存在 .env.demo，把管理员 Key 与 OpenCode 口令注入首页，
省掉手贴凭据。监听地址默认 127.0.0.1，注入内容不出本机。
"""

import functools
import http.server
import os
import pathlib

ROOT = pathlib.Path(__file__).resolve().parent
PORT = int(os.environ.get("DEMO_PAGE_PORT", "18081"))
BIND = os.environ.get("DEMO_PAGE_BIND", "127.0.0.1")
MARKER = "<!--BOOT-->"


def read_env() -> dict[str, str]:
    values: dict[str, str] = {}
    for line in (ROOT / ".env.demo").read_text(encoding="utf-8").splitlines():
        if "=" in line and not line.startswith("#"):
            key, _, value = line.partition("=")
            values[key.strip()] = value.strip()
    return values


def boot_script() -> str:
    env = read_env()
    pairs = {
        "api": f"http://127.0.0.1:{env.get('DEMO_API_PORT', '18811')}",
        "mock": f"http://127.0.0.1:{env.get('DEMO_MOCK_PORT', '18891')}",
        "admin": env.get("ADMIN_API_KEY", ""),
        "opw": env.get("OPENCODE_PASSWORD", ""),
    }
    escaped = {k: str(v).replace("\\", "\\\\").replace('"', '\\"') for k, v in pairs.items()}
    body = ", ".join(f'"{k}": "{v}"' for k, v in escaped.items())
    return f"<script>window.HAPDEMO_BOOT={{{body}}};</script>"


class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, fmt, *args):
        return

    def do_GET(self):  # noqa: N802 - stdlib hook
        if self.path in ("/", "/index.html") and (ROOT / ".env.demo").is_file() and MARKER in (
            ROOT / "web" / "index.html"
        ).read_text(encoding="utf-8"):
            page = (ROOT / "web" / "index.html").read_text(encoding="utf-8").replace(MARKER, boot_script())
            body = page.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)
            return
        return super().do_GET()


def main() -> None:
    handler = functools.partial(Quiet, directory=str(ROOT / "web"))
    with http.server.ThreadingHTTPServer((BIND, PORT), handler) as httpd:
        note = "已注入 .env.demo 凭据" if (ROOT / ".env.demo").is_file() else "未找到 .env.demo，需手贴凭据"
        print(f"demo page: http://{BIND}:{PORT}/  {note}", flush=True)
        httpd.serve_forever()


if __name__ == "__main__":
    main()
