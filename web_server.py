#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""语雀文章只读分析 · 本地 Web 服务（标准库实现）。

用法：
    python web_server.py            # 打开 http://127.0.0.1:8765
    python web_server.py --open     # 同时自动打开浏览器
    python web_server.py --port 9000

说明：
    - 只监听本机回环地址，不对外网开放；
    - 浏览器提交的 Token / Cookie 仅在本次请求内存中使用，不写入磁盘、不写入日志；
    - 服务端对语雀只发送 GET 请求（由 yuque_reader.HttpClient 保证）。
"""

from __future__ import annotations

import argparse
import json
import sys
import time
import traceback
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Dict

import yuque_reader as core

WEB_DIR = Path(__file__).resolve().parent / "web"
MAX_BODY_BYTES = 2_000_000

STATIC_ROUTES = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/index.html": ("index.html", "text/html; charset=utf-8"),
    "/static/style.css": ("style.css", "text/css; charset=utf-8"),
    "/static/app.js": ("app.js", "application/javascript; charset=utf-8"),
}

CSP = (
    "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
    "img-src 'self' data: https: http:; connect-src 'self'; font-src 'self'; "
    "base-uri 'none'; form-action 'self'; frame-ancestors 'none'"
)


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "YuqueReadOnlyWeb/1.0"

    # ---- 基础发送 ----
    def _common_headers(self) -> None:
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy", CSP if self._is_html() else "default-src 'none'")
        self.send_header("X-Frame-Options", "DENY")

    def _is_html(self) -> bool:
        return False

    def _send_bytes(self, status: int, body: bytes, ctype: str, cache: bool = False) -> None:
        try:
            self.send_response(status)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "public, max-age=300" if cache else "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            if ctype.startswith("text/html"):
                self.send_header("Content-Security-Policy", CSP)
                self.send_header("X-Frame-Options", "DENY")
            self.end_headers()
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            self.close_connection = True

    def _send_json(self, status: int, obj: Dict[str, Any]) -> None:
        self._send_bytes(status, json.dumps(obj, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")

    # ---- 路由 ----
    def do_GET(self) -> None:  # noqa: N802
        path = self.path.split("?", 1)[0]
        if path == "/favicon.ico":
            # 页面已内嵌 SVG 图标；部分浏览器仍会探测 /favicon.ico，直接返回 204 避免无效 404。
            self._send_bytes(204, b"", "image/x-icon")
            return
        route = STATIC_ROUTES.get(path)
        if not route:
            self._send_json(404, {"ok": False, "error": "Not Found"})
            return
        filename, ctype = route
        fp = WEB_DIR / filename
        if not fp.is_file():
            self._send_json(404, {"ok": False, "error": f"缺少静态文件 web/{filename}"})
            return
        try:
            body = fp.read_bytes()
        except OSError as e:
            self._send_json(500, {"ok": False, "error": f"读取静态文件失败：{e}"})
            return
        # 本地工具：静态资源不做强缓存，避免更新后浏览器仍使用旧脚本/样式
        self._send_bytes(200, body, ctype, cache=False)

    def do_POST(self) -> None:  # noqa: N802
        path = self.path.split("?", 1)[0]
        if path != "/api/inspect":
            self._send_json(404, {"ok": False, "error": "Not Found"})
            return
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            length = 0
        if length <= 0 or length > MAX_BODY_BYTES:
            self._send_json(413 if length > MAX_BODY_BYTES else 400, {"ok": False, "error": "无效的请求体"})
            return
        try:
            raw = self.rfile.read(length)
            payload = json.loads(raw.decode("utf-8"))
            if not isinstance(payload, dict):
                raise ValueError("JSON 必须是对象")
        except Exception as e:
            self._send_json(400, {"ok": False, "error": f"请求解析失败：{e}"})
            return
        self._handle_inspect(payload)

    # ---- 抓取流式响应 ----
    def _start_stream(self) -> None:
        self.close_connection = True
        self.send_response(200)
        self.send_header("Content-Type", "application/x-ndjson; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Accel-Buffering", "no")
        self.send_header("Connection", "close")
        self.end_headers()

    def _emit(self, obj: Dict[str, Any]) -> None:
        data = (json.dumps(obj, ensure_ascii=False) + "\n").encode("utf-8")
        self.wfile.write(data)
        self.wfile.flush()

    def _handle_inspect(self, payload: Dict[str, Any]) -> None:
        self._start_stream()

        def emit(obj: Dict[str, Any]) -> None:
            self._emit(obj)

        try:
            url = str(payload.get("url") or "").strip()
            token = str(payload.get("token") or "").strip()
            cookie = str(payload.get("cookie") or "").strip()
            ref = core.parse_article_url(url)
            readers = str(payload.get("readers") or "auto").lower()
            if readers not in ("auto", "on", "off"):
                readers = "auto"
            try:
                vdc = int(payload.get("version_detail_count") or 0)
            except (TypeError, ValueError):
                vdc = 0
            vdc = max(0, min(vdc, 20))
            try:
                max_pages = int(payload.get("max_pages") or 8)
            except (TypeError, ValueError):
                max_pages = 8
            max_pages = max(1, min(max_pages, 20))

            emit({"type": "start", "message": "开始只读抓取…"})
            client = core.HttpClient(
                base_url=core.API_BASE, token=token or None, cookie=cookie or None,
                referer=ref.canonical_url, origin=f"{ref.scheme}://{ref.host}",
                timeout=25.0, delay=0.03, max_retries=3,
            )
            inspector = core.Inspector(
                ref, client, max_pages=max_pages,
                enrich_users=bool(payload.get("enrich_users", True)),
                readers_mode=readers,
                version_detail_count=vdc,
                include_extra_actions=bool(payload.get("include_extra_actions", True)),
                group_stats=bool(payload.get("group_stats", False)),
                group_members=bool(payload.get("group_members", False)),
                enrich_workers=5,
                progress=lambda msg: emit({"type": "progress", "message": msg}),
            )
            report = inspector.run()
            inp = report.get("input") or {}
            base = core.sanitize_filename(f"{inp.get('group')}_{inp.get('book')}_{inp.get('doc')}")
            markdown = core.render_markdown(report, article_filename=f"{base}.article.md")
            article_md = core.build_article_markdown(report)
            emit({
                "type": "result", "report": report, "markdown": markdown,
                "article_markdown": article_md, "file_base": base,
            })
        except (core.YuqueError, ValueError) as e:
            try:
                emit({"type": "error", "message": str(e)})
            except OSError:
                pass
        except core.HttpError as e:
            try:
                emit({"type": "error", "message": f"HTTP {e.status}: {e.message}"})
            except OSError:
                pass
        except (BrokenPipeError, ConnectionResetError):
            self.close_connection = True
        except Exception as e:  # 服务端堆栈只打印到本机控制台，不含 Token/Cookie
            traceback.print_exc()
            try:
                emit({"type": "error", "message": f"服务内部错误：{e}"})
            except OSError:
                pass

    # 只记录简短访问日志（方法/路径/状态），不含请求体与请求头
    def log_message(self, fmt: str, *args: Any) -> None:
        try:
            sys.stderr.write("[%s] %s\n" % (time.strftime("%H:%M:%S"), fmt % args))
        except Exception:
            pass


class LocalServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True


def main(argv: Any = None) -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[attr-defined]
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[attr-defined]
    except Exception:
        pass
    parser = argparse.ArgumentParser(description="语雀文章只读分析 · 本地 Web 服务")
    parser.add_argument("--host", default="127.0.0.1", help="监听地址（默认 127.0.0.1，仅本机可访问）")
    parser.add_argument("--port", type=int, default=8765, help="端口（默认 8765）")
    parser.add_argument("--open", action="store_true", help="启动后自动打开默认浏览器")
    args = parser.parse_args(argv)

    if not (WEB_DIR / "index.html").is_file():
        print(f"缺少前端文件：{WEB_DIR / 'index.html'}", file=sys.stderr)
        return 1
    try:
        httpd = LocalServer((args.host, args.port), Handler)
    except OSError as e:
        print(f"无法监听 {args.host}:{args.port}：{e}", file=sys.stderr)
        print("端口可能已被占用，请尝试：python web_server.py --port 8766", file=sys.stderr)
        return 1
    url = f"http://{args.host}:{args.port}/"
    print("语雀文章只读分析（本地网页版）")
    print(f"  打开：{url}")
    print("  仅只读 GET · Token/Cookie 仅用于本次请求，不写入磁盘 · Ctrl+C 结束")
    if args.open:
        try:
            webbrowser.open(url)
        except Exception:
            pass
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\n已停止。")
    finally:
        httpd.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
