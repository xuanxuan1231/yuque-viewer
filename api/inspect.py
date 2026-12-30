# -*- coding: utf-8 -*-
"""Vercel Python Serverless Function · POST /api/inspect（只读抓取）。

WSGI 入口 `app`。只接收 POST JSON，复用 yuque_reader.run_inspect 执行只读抓取，
返回 NDJSON（start / progress / result / error）。Token 与 Cookie 仅在本次请求内存中使用，
不写入磁盘、响应或日志。
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, List

# Vercel 打包后 yuque_reader.py 位于项目根目录（api/ 的上一级）；本地运行同理。
ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import yuque_reader as core  # noqa: E402

MAX_BODY_BYTES = 2_000_000


def _json_response(status: int, obj: Dict[str, Any], start_response: Callable) -> List[bytes]:
    body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
    headers = [
        ("Content-Type", "application/json; charset=utf-8"),
        ("Content-Length", str(len(body))),
        ("Cache-Control", "no-store"),
        ("X-Content-Type-Options", "nosniff"),
        ("Referrer-Policy", "no-referrer"),
    ]
    start_response(f"{status} {_reason(status)}", headers)
    return [body]


def _reason(status: int) -> str:
    return {
        200: "OK", 400: "Bad Request", 404: "Not Found",
        405: "Method Not Allowed", 413: "Payload Too Large",
        500: "Internal Server Error",
    }.get(status, "OK")


def _read_body(environ: Dict[str, Any]) -> bytes:
    try:
        length = int(environ.get("CONTENT_LENGTH") or 0)
    except (TypeError, ValueError):
        length = 0
    if length < 0:
        length = 0
    stream = environ.get("wsgi.input")
    if stream is None or length == 0:
        return b""
    return stream.read(length)


def app(environ: Dict[str, Any], start_response: Callable) -> Iterable[bytes]:
    method = str(environ.get("REQUEST_METHOD") or "GET").upper()
    if method != "POST":
        headers = [("Allow", "POST")]
        body = json.dumps({"ok": False, "error": "Method Not Allowed"}, ensure_ascii=False).encode("utf-8")
        start_response("405 Method Not Allowed", headers + [
            ("Content-Type", "application/json; charset=utf-8"),
            ("Content-Length", str(len(body))),
            ("Cache-Control", "no-store"),
        ])
        return [body]

    try:
        length = int(environ.get("CONTENT_LENGTH") or 0)
    except (TypeError, ValueError):
        length = 0
    if length <= 0 or length > MAX_BODY_BYTES:
        return _json_response(
            413 if length > MAX_BODY_BYTES else 400,
            {"ok": False, "error": "无效的请求体"},
            start_response,
        )

    try:
        raw = _read_body(environ)
        payload = json.loads(raw.decode("utf-8"))
        if not isinstance(payload, dict):
            raise ValueError("JSON 必须是对象")
    except Exception as e:
        return _json_response(400, {"ok": False, "error": f"请求解析失败：{e}"}, start_response)

    events: List[Dict[str, Any]] = []
    try:
        core.run_inspect(payload, events.append, enrich_workers=5)
    except Exception as e:  # 最后一道兜底；不输出请求体与凭据
        events.append({"type": "error", "message": f"服务内部错误：{e}"})

    lines = [json.dumps(ev, ensure_ascii=False) for ev in events]
    body = ("\n".join(lines) + ("\n" if lines else "")).encode("utf-8")
    headers = [
        ("Content-Type", "application/x-ndjson; charset=utf-8"),
        ("Content-Length", str(len(body))),
        ("Cache-Control", "no-store"),
        ("X-Content-Type-Options", "nosniff"),
        ("Referrer-Policy", "no-referrer"),
        ("X-Accel-Buffering", "no"),
    ]
    start_response("200 OK", headers)
    return [body]
