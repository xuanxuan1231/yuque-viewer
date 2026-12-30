# -*- coding: utf-8 -*-
"""Vercel Python Serverless Function · POST /api/inspect（只读抓取，流式返回）。

WSGI 入口 `app`。只接收 POST JSON，复用 yuque_reader.run_inspect 执行只读抓取，
并边抓取边以 NDJSON（start / progress / result / error）流式返回给浏览器：
抓取在后台线程执行，WSGI 生成器从队列逐条 yield 事件，浏览器可实时显示状态。

Token 与 Cookie 仅在本次请求内存中使用，不写入磁盘、响应或日志。
"""

from __future__ import annotations

import json
import os
import queue
import sys
import threading
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, List, Optional

# Vercel 打包后 yuque_reader.py 位于项目根目录（api/ 的上一级）；本地运行同理。
ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import yuque_reader as core  # noqa: E402

MAX_BODY_BYTES = 2_000_000
# Vercel 函数（Fluid Compute）Hobby 计划最长 300 秒；默认预算 280 秒，
# 预留约 20 秒给报告生成、序列化与传输；正常抓取会在预算内完整返回。
DEFAULT_TIME_BUDGET_SECONDS = 280.0
_TIME_BUDGET_ENV = "YUQUE_TIME_BUDGET_SECONDS"


def _time_budget_seconds() -> float:
    raw = os.environ.get(_TIME_BUDGET_ENV, "").strip()
    if raw:
        try:
            val = float(raw)
        except ValueError:
            val = DEFAULT_TIME_BUDGET_SECONDS
        if val >= 1.0:
            return min(val, 3600.0)
    return DEFAULT_TIME_BUDGET_SECONDS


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


def _stream_inspect(payload: Dict[str, Any], start_response: Callable) -> Iterable[bytes]:
    """启动后台抓取线程，返回 WSGI 生成器逐条流式输出 NDJSON 事件。"""
    lines: "queue.Queue[Optional[str]]" = queue.Queue()
    closed = threading.Event()

    def emit(obj: Dict[str, Any]) -> None:
        if closed.is_set():
            return
        try:
            line = json.dumps(obj, ensure_ascii=False)
        except Exception:
            line = json.dumps({"type": "error", "message": "响应序列化失败"}, ensure_ascii=False)
        lines.put(line + "\n")

    def worker() -> None:
        try:
            core.run_inspect(
                payload,
                emit,
                enrich_workers=5,
                time_budget=_time_budget_seconds(),
            )
        except Exception as e:  # 最后一道兜底；不输出请求体与凭据
            emit({"type": "error", "message": f"服务内部错误：{e}"})
        finally:
            lines.put(None)

    # 先发送响应头，再逐块输出；不设置 Content-Length，保持流式传输。
    headers = [
        ("Content-Type", "application/x-ndjson; charset=utf-8"),
        ("Cache-Control", "no-store"),
        ("X-Content-Type-Options", "nosniff"),
        ("Referrer-Policy", "no-referrer"),
        ("X-Accel-Buffering", "no"),
    ]
    start_response("200 OK", headers)

    def generate() -> Iterable[bytes]:
        t = threading.Thread(target=worker, name="yuque-inspect-stream", daemon=True)
        t.start()
        try:
            while True:
                line = lines.get()
                if line is None:
                    break
                yield line.encode("utf-8")
        except GeneratorExit:
            # 浏览器断开后停止继续入队；后台线程会受时间预算限制自行收尾。
            closed.set()
            raise

    return generate()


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

    return _stream_inspect(payload, start_response)
