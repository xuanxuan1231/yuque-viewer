#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""语雀文章只读分析工具（yuque_reader.py）。

用途：
  - 输入语雀文章链接，抓取文章正文、元数据、目录、历史版本、评论、点赞等只读信息；
  - 汇总所有涉及的用户（作者、编辑者、版本发布者、贡献者、评论者、被回复者、提及者、点赞者、读者等），
    尽量补全名称、ID、登录名（URL 用户名）、主页、部门、职位、所在地等；
  - 输出 JSON + Markdown 报告。

只读保证：
  本工具对语雀只发送 HTTP GET 请求，不包含任何写入、修改、删除或回滚语雀数据的调用。
  Token / Cookie 只从本地 .env、环境变量或命令行参数读取，不会写入报告或日志。
"""

from __future__ import annotations

import argparse
import http.client
import json
import os
import re
import ssl
import sys
import threading
import time
import traceback
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from html.parser import HTMLParser
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

TOOL_NAME = "yuque_reader.py"
TOOL_VERSION = "1.0.0"
API_BASE = "https://www.yuque.com"
TOKEN_ENV = "YUQUE_TOKEN"
COOKIE_ENV = "YUQUE_COOKIE"
BEIJING_TZ = timezone(timedelta(hours=8))
# 逐用户资料补全默认并发数（纯 IO 等待；读取 1000+ 位读者时显著缩短耗时）
DEFAULT_ENRICH_WORKERS = 24
# 全局最小请求间隔（秒）：并发请求共享此节流；遇到 429 会自动放慢并暂停
DEFAULT_REQUEST_DELAY = 0.012
MAX_ENRICH_WORKERS = 64

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0 Safari/537.36 YuqueReadOnlyInspector/1.0"
)

ROLE_WEIGHTS = [
    ("文档作者", 1000), ("最后编辑", 900), ("贡献者", 850), ("历史版本", 800),
    ("评论者", 700), ("被回复", 650), ("提及", 600), ("点赞者", 500),
    ("Watch", 450), ("Follow", 450), ("读者", 400), ("团队所有者", 300),
    ("知识库创建者", 250), ("团队成员", 200),
]

ENRICH_ENDPOINTS = [
    ("profile", "/api/users/{uid}/profile", "Web · 用户公开资料 profile（部门/职位/所在地）"),
    ("organizations", "/api/users/{uid}/organizations", "Web · 用户所属组织 organizations"),
    ("groups", "/api/users/{uid}/groups", "Web · 用户所属团队 groups"),
]

# 组织空间（如 https://pkuschool.yuque.com）的 profile 接口：只有登录会话（Cookie）才会返回
# departments（例如 ["北大附中", "北大附中-教师-高中部"]），公开 Token / 未登录时只返回空壳。
ORG_PROFILE_KEY = "org_profile"
ORG_PROFILE_LABEL = "Web · 组织内用户资料 profile（部门 departments/职位/组织名）"


# ---------------------------------------------------------------------------
# .env 与通用小工具
# ---------------------------------------------------------------------------

def load_dotenv_files(paths: Optional[List[Path]] = None) -> None:
    """读取简单的 KEY=VALUE .env 文件；已存在的环境变量优先，不会被覆盖。"""
    if paths is None:
        paths = [Path.cwd() / ".env", Path(__file__).resolve().parent / ".env"]
    seen = set()
    for p in paths:
        try:
            rp = p.resolve()
        except OSError:
            continue
        if rp in seen or not p.is_file():
            continue
        seen.add(rp)
        try:
            lines = p.read_text(encoding="utf-8-sig").splitlines()
        except OSError:
            continue
        for line in lines:
            s = line.strip()
            if not s or s.startswith("#") or "=" not in s:
                continue
            if s.startswith("export "):
                s = s[len("export "):].strip()
            key, val = s.split("=", 1)
            key, val = key.strip(), val.strip()
            if len(val) >= 2 and val[0] == val[-1] and val[0] in ("'", '"'):
                val = val[1:-1]
            if key and key not in os.environ:
                os.environ[key] = val


def now_utc() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def fmt_time(value: Any, beijing: bool = True) -> str:
    """把 ISO 时间格式化为可读字符串；默认北京时间（UTC+8）。失败时原样返回。"""
    if value in (None, ""):
        return "-"
    s = str(value).strip()
    if "T" not in s:
        return s
    try:
        dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        if beijing:
            dt = dt.astimezone(BEIJING_TZ)
            return dt.strftime("%Y-%m-%d %H:%M:%S")
        return dt.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
    except Exception:
        return s


def fmt_date(value: Any) -> str:
    if not value:
        return "-"
    return str(value)[:10]


def iso_timestamp(value: Any) -> float:
    """把 ISO 时间字符串转为 UTC 秒级时间戳，用于排序；无法解析时返回 -1。"""
    if value in (None, ""):
        return -1.0
    try:
        dt = datetime.fromisoformat(str(value).strip().replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.timestamp()
    except Exception:
        return -1.0


def first_val(*vals: Any) -> Any:
    """返回第一个非 None 且非空字符串的值。"""
    for v in vals:
        if v is None:
            continue
        if isinstance(v, str) and not v.strip():
            continue
        return v
    return None


def first_not_none(*vals: Any) -> Any:
    for v in vals:
        if v is not None:
            return v
    return None


def unwrap(resp: Any) -> Any:
    if isinstance(resp, dict) and "data" in resp:
        return resp["data"]
    return resp


def as_list(resp: Any) -> List[Any]:
    data = unwrap(resp)
    return data if isinstance(data, list) else []


def fmt_department(raw: Any) -> str:
    """把语雀返回的部门路径格式化为可读文本：'北大附中-教师-高中部' → '北大附中 - 教师 - 高中部'。"""
    s = str(raw or "").strip()
    if not s:
        return ""
    return " - ".join(part.strip() for part in re.split(r"\s*-\s*", s) if part.strip())


def clean_department_list(values: Any) -> List[str]:
    """去重并清理部门原始路径列表（保留接口原始顺序与文本）。"""
    out: List[str] = []
    if not isinstance(values, (list, tuple)):
        return out
    for v in values:
        if isinstance(v, str) and v.strip():
            s = v.strip()
            if s not in out:
                out.append(s)
    return out


def org_profile_has_fields(data: Any) -> bool:
    """判断 org profile 是否真的返回了组织内资料（未登录/Cookie 失效时仅返回 {"_serializer": ...}）。"""
    if not isinstance(data, dict):
        return False
    if "departments" in data or "department" in data or "orgName" in data:
        return True
    return any(data.get(k) not in (None, "") for k in ("job_title", "location", "description", "role", "status", "isPublicUser"))


def is_yuque_subdomain_host(url: Any) -> Optional[str]:
    """校验并规范化语雀站点地址；仅接受 https://*.yuque.com，避免把 Cookie 发送到非语雀域名。"""
    try:
        sp = urllib.parse.urlparse(str(url or "").strip())
    except Exception:
        return None
    if sp.scheme != "https":
        return None
    host = (sp.hostname or "").lower()
    if not host.endswith(".yuque.com") or not re.fullmatch(r"[a-z0-9.-]+", host):
        return None
    return f"https://{host}"


def get_in(obj: Any, *keys: str, default: Any = None) -> Any:
    cur = obj
    for k in keys:
        if isinstance(cur, dict) and k in cur:
            cur = cur[k]
        else:
            return default
    return default if cur is None else cur


def q(seg: Any) -> str:
    return urllib.parse.quote(str(seg), safe="")


def sanitize_filename(name: str) -> str:
    name = re.sub(r"[^\w.\-\u4e00-\u9fff]+", "_", name, flags=re.UNICODE).strip("._")
    return name or "yuque_report"


def md_cell(value: Any) -> str:
    if value is None:
        return "-"
    s = str(value).replace("\r\n", "\n").replace("\r", "\n").strip()
    if s == "":
        return "-"
    s = s.replace("|", "\\|").replace("\n", "<br>")
    return s


def md_link_text(text: str) -> str:
    return str(text).replace("[", "\\[").replace("]", "\\]")


# ---------------------------------------------------------------------------
# 链接解析
# ---------------------------------------------------------------------------

@dataclass
class ArticleRef:
    original_url: str
    scheme: str
    host: str
    group: str
    book: str
    doc: str

    @property
    def canonical_url(self) -> str:
        return f"https://{self.host}/{self.group}/{self.book}/{self.doc}"

    @property
    def www_url(self) -> str:
        return f"https://www.yuque.com/{self.group}/{self.book}/{self.doc}"


def parse_article_url(url: str) -> ArticleRef:
    """解析语雀文章链接，例如 https://pkuschool.yuque.com/tqpgmr/helloswx/myxlf。"""
    raw = (url or "").strip()
    if not raw:
        raise ValueError("链接为空")
    if not re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]*://", raw):
        raw = "https://" + raw
    sp = urllib.parse.urlsplit(raw)
    scheme = sp.scheme.lower() or "https"
    host = (sp.hostname or "").lower()
    if not host.endswith(".yuque.com"):
        raise ValueError(f"仅支持 *.yuque.com 的语雀链接，当前域名：{host or '空'}")
    parts = [urllib.parse.unquote(p) for p in sp.path.split("/") if p]
    if len(parts) < 3:
        raise ValueError("无法从链接中解析出 group/book/doc 三段路径，请使用文章完整链接（形如 /团队/知识库/文档）")
    group, book, doc = parts[0], parts[1], parts[2]
    return ArticleRef(original_url=url.strip(), scheme=scheme, host=host, group=group, book=book, doc=doc)


# ---------------------------------------------------------------------------
# HTML 正文/评论提取
# ---------------------------------------------------------------------------

class ContentExtractor(HTMLParser):
    BLOCK_TAGS = {
        "p", "div", "br", "li", "ul", "ol", "tr", "table", "h1", "h2", "h3",
        "h4", "h5", "h6", "blockquote", "pre", "section", "article", "hr",
    }
    SKIP_TAGS = {"script", "style", "noscript", "template"}

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.text_parts: List[str] = []
        self.links: List[Dict[str, str]] = []
        self.images: List[Dict[str, str]] = []
        self._skip_depth = 0
        self._a_stack: List[Dict[str, Any]] = []

    def handle_starttag(self, tag: str, attrs: List[Tuple[str, Optional[str]]]) -> None:
        tag = tag.lower()
        ad = {k.lower(): (v or "") for k, v in attrs}
        if tag in self.SKIP_TAGS:
            self._skip_depth += 1
            return
        if tag in self.BLOCK_TAGS:
            self.text_parts.append("\n")
        if tag == "a":
            href = (ad.get("href") or ad.get("data-href") or "").strip()
            self._a_stack.append({"href": href, "text": []})
        elif tag == "img":
            src = (ad.get("src") or ad.get("data-src") or "").strip()
            if src:
                self.images.append({"url": src, "alt": (ad.get("alt") or ad.get("title") or "").strip()})

    def handle_startendtag(self, tag: str, attrs: List[Tuple[str, Optional[str]]]) -> None:
        self.handle_starttag(tag, attrs)
        if tag.lower() in self.SKIP_TAGS:
            self._skip_depth = max(0, self._skip_depth - 1)

    def handle_endtag(self, tag: str) -> None:
        tag = tag.lower()
        if tag in self.SKIP_TAGS:
            self._skip_depth = max(0, self._skip_depth - 1)
            return
        if tag == "a" and self._a_stack:
            top = self._a_stack.pop()
            href = top["href"].strip()
            text = re.sub(r"\s+", " ", "".join(top["text"])).strip()
            if href and not href.lower().startswith("javascript:"):
                self.links.append({"url": href, "text": text or href})
        if tag in self.BLOCK_TAGS:
            self.text_parts.append("\n")

    def handle_data(self, data: str) -> None:
        if self._skip_depth:
            return
        self.text_parts.append(data)
        if self._a_stack:
            self._a_stack[-1]["text"].append(data)

    def result(self) -> Dict[str, Any]:
        raw = "".join(self.text_parts)
        lines = []
        for line in raw.splitlines():
            line = re.sub(r"[ \t\f\v\u00a0]+", " ", line).strip()
            if line:
                lines.append(line)
            elif lines and lines[-1] != "":
                lines.append("")
        text = "\n".join(lines).strip()
        return {"text": text, "links": dedupe_assets(self.links), "images": dedupe_assets(self.images)}


def dedupe_assets(items: Iterable[Dict[str, str]]) -> List[Dict[str, str]]:
    seen = set()
    out = []
    for it in items:
        url = (it.get("url") or "").strip()
        if not url or url in seen:
            continue
        seen.add(url)
        out.append(it)
    return out


def extract_content(html_text: Optional[str]) -> Dict[str, Any]:
    if not html_text:
        return {"text": "", "links": [], "images": []}
    parser = ContentExtractor()
    try:
        parser.feed(str(html_text))
        parser.close()
    except Exception:
        return {"text": re.sub(r"<[^>]+>", " ", str(html_text)).strip(), "links": [], "images": []}
    return parser.result()


def extract_markdown_assets(md_text: Optional[str]) -> Dict[str, Any]:
    if not md_text:
        return {"links": [], "images": []}
    images = []
    links = []
    for m in re.finditer(r"!\[([^\]]*)\]\((https?://[^)\s]+)[^)]*\)", md_text):
        images.append({"url": m.group(2), "alt": m.group(1) or ""})
    for m in re.finditer(r"(?<!!)\[([^\]]*)\]\((https?://[^)\s]+)[^)]*\)", md_text):
        links.append({"url": m.group(2), "text": m.group(1) or m.group(2)})
    return {"links": dedupe_assets(links), "images": dedupe_assets(images)}


def extract_appdata(html_text: str) -> Optional[Dict[str, Any]]:
    """从语雀公开页面 HTML 中解析 window.appData。"""
    if not html_text:
        return None
    m = re.search(
        r"window\.appData\s*=\s*JSON\.parse\(\s*decodeURIComponent\(\s*([\"'])(.*?)\1\s*\)\s*\)",
        html_text, re.S,
    )
    if m:
        try:
            return json.loads(urllib.parse.unquote(m.group(2)))
        except Exception:
            pass
    idx = html_text.find("window.appData")
    if idx != -1:
        eq = html_text.find("=", idx)
        if eq != -1:
            s = html_text[eq + 1:].lstrip()
            if s.startswith("JSON.parse"):
                m2 = re.search(r"decodeURIComponent\(\s*([\"'])(.*?)\1\s*\)", s, re.S)
                if m2:
                    try:
                        return json.loads(urllib.parse.unquote(m2.group(2)))
                    except Exception:
                        return None
            try:
                obj, _ = json.JSONDecoder().raw_decode(s)
                return obj if isinstance(obj, dict) else None
            except Exception:
                return None
    return None


def deep_extract_users(obj: Any) -> List[Dict[str, Any]]:
    """从任意接口响应中递归提取“像用户对象”的字典（按 id 去重）。"""
    found: Dict[int, Dict[str, Any]] = {}

    def walk(x: Any) -> None:
        if isinstance(x, dict):
            uid = x.get("id")
            typ = x.get("type")
            if (
                isinstance(uid, int) and not isinstance(uid, bool)
                and typ not in ("Group", "Book", "Doc", "Organization", "Repo", "Team")
                and ("login" in x or typ == "User")
                and ("login" in x or "name" in x)
            ):
                found.setdefault(uid, x)
            for v in x.values():
                walk(v)
        elif isinstance(x, list):
            for v in x:
                walk(v)

    walk(obj)
    return list(found.values())


def deep_find_strings(obj: Any, keys: Tuple[str, ...]) -> List[str]:
    """递归查找指定键名下的非空字符串值。"""
    out: List[str] = []

    def walk(x: Any) -> None:
        if isinstance(x, dict):
            for k, v in x.items():
                if k in keys and isinstance(v, str) and v.strip():
                    out.append(v.strip())
                else:
                    walk(v)
        elif isinstance(x, list):
            for v in x:
                walk(v)

    walk(obj)
    return out
# ---------------------------------------------------------------------------
# 只读 HTTP 客户端：只实现 GET
# ---------------------------------------------------------------------------

class HttpError(Exception):
    def __init__(self, status: Optional[int], message: str, url: str = ""):
        self.status = status
        self.message = message or ""
        self.url = url
        super().__init__(f"HTTP {status}: {self.message}" if status else self.message)


class _HTTPStatusError(Exception):
    """内部使用：统一封装非 2xx 响应（兼容 urllib HTTPError 与 http.client 响应）。"""

    def __init__(self, code: int, headers: Any, body: bytes, url: str = "") -> None:
        self.code = int(code)
        self.headers = headers
        self._body = body or b""
        self.url = url
        super().__init__(f"HTTP {self.code}")

    def read(self) -> bytes:
        return self._body

    def close(self) -> None:
        return None


class HttpClient:
    """只提供 GET 请求的 HTTP 客户端；不实现 POST/PUT/PATCH/DELETE。

    对 `/api/` JSON 接口按线程复用 HTTP(S) 长连接（keep-alive），避免逐请求 TLS 握手；
    未使用代理时自动启用，使用系统/环境代理或非 API 页面时回退 urllib。
    """

    def __init__(
        self,
        base_url: str = API_BASE,
        token: Optional[str] = None,
        cookie: Optional[str] = None,
        referer: Optional[str] = None,
        origin: Optional[str] = None,
        timeout: float = 25.0,
        delay: float = 0.08,
        max_retries: int = 3,
        verbose: bool = False,
        deadline: Optional[float] = None,
        keepalive: bool = True,
    ) -> None:
        self.base_url = (base_url or API_BASE).rstrip("/")
        token_val = re.sub(r"[\r\n]+", "", (token or "").strip())
        if token_val.lower().startswith("x-auth-token:"):
            token_val = token_val.split(":", 1)[1].strip()
        self.token = token_val or None
        cookie_val = (cookie or "").strip()
        if cookie_val:
            # 容忍直接粘贴 DevTools 里的 "cookie: xxx" 或换行折行；Cookie 头必须是单行
            cookie_val = re.sub(r"(?i)^cookie\s*:\s*", "", cookie_val)
            cookie_val = re.sub(r"[\r\n]+", " ", cookie_val).strip()
        self.cookie = cookie_val or None
        self.referer = referer
        self.origin = origin
        self.timeout = max(3.0, float(timeout))
        self.delay = max(0.0, float(delay))
        self.max_retries = max(1, int(max_retries))
        self.verbose = verbose
        self.keepalive = bool(keepalive)
        # 可选的总时间预算截止点（time.monotonic() 时间戳），用于 Vercel 等有函数时限的环境
        self.deadline: Optional[float] = None if deadline is None else float(deadline)
        self.request_log: List[Dict[str, Any]] = []
        self._requests_started = 0
        # 多线程并发 GET 时保护请求计数、访问日志与请求起始节流
        self._lock = threading.Lock()
        self._next_request_at = 0.0
        # 线程本地长连接池（key = (scheme, host, port)），避免跨线程共享 socket
        self._thread_local = threading.local()
        self._ssl_ctx: Optional[ssl.SSLContext] = None
        self._ssl_lock = threading.Lock()
        self._proxy_checked = False
        self._proxy_map: Dict[str, str] = {}

    def _headers(self, auth: bool = True, accept: Optional[str] = None) -> Dict[str, str]:
        h = {
            "User-Agent": USER_AGENT,
            "Accept": accept or "application/json, text/plain, */*",
            "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.7",
        }
        if auth and self.token:
            h["X-Auth-Token"] = self.token
        if self.cookie:
            h["Cookie"] = self.cookie
        if self.referer:
            h["Referer"] = self.referer
        if self.origin:
            h["Origin"] = self.origin
        return h

    def build_url(self, path: str, params: Optional[Dict[str, Any]] = None) -> str:
        if path.startswith("http://") or path.startswith("https://"):
            url = path
        else:
            url = self.base_url + (path if path.startswith("/") else "/" + path)
        if params:
            clean = [(k, v) for k, v in params.items() if v is not None]
            if clean:
                qs = urllib.parse.urlencode(clean, doseq=True)
                url += ("&" if "?" in url else "?") + qs
        return url

    @staticmethod
    def _extract_error(body: bytes, status: Optional[int]) -> str:
        text = body.decode("utf-8", "replace").strip() if body else ""
        if text:
            try:
                j = json.loads(text)
                if isinstance(j, dict):
                    msg = j.get("message") or j.get("error") or j.get("msg")
                    if msg:
                        return str(msg)
            except Exception:
                pass
            return re.sub(r"\s+", " ", text)[:240]
        return f"HTTP {status}" if status else "请求失败"

    def _remaining(self) -> Optional[float]:
        if self.deadline is None:
            return None
        return self.deadline - time.monotonic()

    def _throttle(self) -> None:
        """全局请求起始节流：多线程时仍保持 delay 的最小请求间隔，避免并发突发触发限流。"""
        if self.delay <= 0:
            return
        with self._lock:
            now = time.monotonic()
            start_at = max(now, self._next_request_at)
            self._next_request_at = start_at + self.delay
        wait = start_at - time.monotonic()
        if wait > 0:
            time.sleep(wait)

    def _log(self, label: str, url: str, status: Optional[int], ok: bool, nbytes: int, error: Optional[str]) -> None:
        entry: Dict[str, Any] = {
            "label": label, "method": "GET", "url": url, "status": status, "ok": ok, "bytes": nbytes,
        }
        if error:
            entry["error"] = error
        with self._lock:
            self.request_log.append(entry)
            if self.verbose:
                mark = "OK " if ok else "ERR"
                line = f"[{mark}] {status or '-'} {label} {url}"
                if error:
                    line += f" -> {error}"
                try:
                    print(line, file=sys.stderr)
                except Exception:
                    pass

    def _get_ssl_context(self) -> ssl.SSLContext:
        with self._ssl_lock:
            if self._ssl_ctx is None:
                self._ssl_ctx = ssl.create_default_context()
            return self._ssl_ctx

    def _new_connection(self, scheme: str, host: str, port: int, timeout: float) -> Any:
        if scheme == "https":
            return http.client.HTTPSConnection(host, port, timeout=timeout, context=self._get_ssl_context())
        return http.client.HTTPConnection(host, port, timeout=timeout)

    def _has_proxy_for(self, scheme: str, host: str) -> bool:
        if not self._proxy_checked:
            try:
                self._proxy_map = dict(urllib.request.getproxies() or {})
            except Exception:
                self._proxy_map = {}
            self._proxy_checked = True
        if not self._proxy_map:
            return False
        try:
            if host and urllib.request.proxy_bypass(host):
                return False
        except Exception:
            pass
        return bool(self._proxy_map.get(scheme) or self._proxy_map.get("all"))

    def _thread_conns(self) -> Dict[Tuple[str, str, int], Any]:
        conns = getattr(self._thread_local, "conns", None)
        if conns is None:
            conns = {}
            self._thread_local.conns = conns
        return conns

    def _drop_conn(self, key: Tuple[str, str, int]) -> None:
        conn = self._thread_conns().pop(key, None)
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass

    def _urllib_get(self, url: str, headers: Dict[str, str], timeout: float) -> Tuple[int, bytes]:
        req = urllib.request.Request(url, headers=headers, method="GET")
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                body = resp.read()
                status = int(getattr(resp, "status", 200) or 200)
                return status, body
        except urllib.error.HTTPError as e:
            try:
                body = e.read()
            except Exception:
                body = b""
            try:
                close = getattr(e, "close", None)
                if callable(close):
                    close()
            except Exception:
                pass
            hdrs = getattr(e, "headers", None)
            if hdrs is None:
                hdrs = getattr(e, "hdrs", None)
            raise _HTTPStatusError(int(e.code), hdrs, body, url)

    def _keepalive_get(self, parts: Any, headers: Dict[str, str], timeout: float) -> Optional[Tuple[int, bytes]]:
        scheme = parts.scheme
        host = parts.hostname or ""
        port = parts.port or (443 if scheme == "https" else 80)
        path = parts.path or "/"
        if parts.query:
            path += "?" + parts.query
        key = (scheme, host, port)
        conns = self._thread_conns()
        last_exc: Optional[BaseException] = None
        for fresh_try in range(2):
            conn = conns.get(key)
            reused = conn is not None and getattr(conn, "sock", None) is not None
            if conn is None:
                conn = self._new_connection(scheme, host, port, timeout)
                conns[key] = conn
            try:
                try:
                    conn.timeout = timeout
                    if getattr(conn, "sock", None) is not None:
                        conn.sock.settimeout(timeout)
                except Exception:
                    pass
                # 只发送 GET，不传请求体
                conn.request("GET", path, headers=headers)
                resp = conn.getresponse()
                status = int(resp.status)
                resp_headers = resp.headers
                body = resp.read()
                if bool(getattr(resp, "will_close", False)):
                    self._drop_conn(key)
                if 300 <= status < 400:
                    # 重定向交给 urllib 处理，避免与既有行为不一致
                    self._drop_conn(key)
                    return None
                if status >= 400:
                    raise _HTTPStatusError(status, resp_headers, body, parts.geturl())
                return status, body
            except _HTTPStatusError:
                raise
            except (http.client.HTTPException, OSError) as e:
                # 复用的长连接可能已被对端关闭：丢弃并立即用新连接重试一次
                self._drop_conn(key)
                last_exc = e
                if reused and fresh_try == 0:
                    if self.deadline is not None:
                        rem = self._remaining()
                        if rem is not None and rem <= 0.2:
                            raise
                        if rem is not None:
                            timeout = max(0.5, min(self.timeout, rem))
                    continue
                raise
        if last_exc is not None:
            raise last_exc
        return None

    def _open_url(self, url: str, headers: Dict[str, str], timeout: float) -> Tuple[int, bytes]:
        parts = urllib.parse.urlsplit(url)
        if (
            self.keepalive
            and parts.scheme in ("http", "https")
            and parts.path.startswith("/api/")
            and not self._has_proxy_for(parts.scheme, parts.hostname or "")
        ):
            result = self._keepalive_get(parts, headers, timeout)
            if result is not None:
                return result
        return self._urllib_get(url, headers, timeout)

    def _on_rate_limited(self, wait: float) -> None:
        """429 时全局暂停并发请求并适当放慢后续请求间隔，避免其它线程继续撞限流。"""
        with self._lock:
            now = time.monotonic()
            self._next_request_at = max(self._next_request_at, now + max(0.0, wait))
            self.delay = min(max(self.delay * 1.5, 0.02), 0.25)

    def _request(self, url: str, *, label: str, auth: bool = True, accept: Optional[str] = None) -> Tuple[bytes, int]:
        last_err: Optional[HttpError] = None
        for attempt in range(1, self.max_retries + 1):
            rem = self._remaining()
            if rem is not None and rem <= 0:
                raise last_err or HttpError(None, "超过抓取时间预算，已放弃请求", url)
            self._throttle()
            rem = self._remaining()
            if rem is not None and rem <= 0:
                raise last_err or HttpError(None, "超过抓取时间预算，已放弃请求", url)
            with self._lock:
                self._requests_started += 1
            headers = self._headers(auth=auth, accept=accept)
            # 有时限时把单次超时也限制在剩余预算内，避免单个请求拖过截止点
            req_timeout = self.timeout if rem is None else max(0.5, min(self.timeout, rem))
            try:
                status, body = self._open_url(url, headers, req_timeout)
                self._log(label, url, status, True, len(body), None)
                return body, status
            except _HTTPStatusError as e:
                status = int(e.code)
                body = e.read()
                msg = self._extract_error(body, status)
                self._log(label, url, status, False, len(body), msg)
                e.close()
                if status in (429, 500, 502, 503, 504) and attempt < self.max_retries:
                    if status == 429:
                        wait = min(3.0 * attempt, 10.0)
                    else:
                        wait = max(min(4.0 * attempt, 12.0), self.delay)
                    ra = None
                    try:
                        ra = e.headers.get("Retry-After") if e.headers else None
                    except Exception:
                        ra = None
                    if ra and str(ra).strip().isdigit():
                        wait = min(float(str(ra).strip()), 20.0)
                    if status == 429:
                        self._on_rate_limited(wait)
                    rem = self._remaining()
                    if rem is not None and wait >= rem:
                        raise HttpError(status, msg, url)
                    time.sleep(wait)
                    last_err = HttpError(status, msg, url)
                    continue
                raise HttpError(status, msg, url)
            except (urllib.error.URLError, TimeoutError, ConnectionError, OSError, http.client.HTTPException) as e:
                reason = getattr(e, "reason", e)
                msg = f"网络错误：{reason}"
                self._log(label, url, None, False, 0, msg)
                if attempt < self.max_retries:
                    wait = min(1.5 * attempt, 5.0)
                    rem = self._remaining()
                    if rem is not None and wait >= rem:
                        raise HttpError(None, msg, url)
                    time.sleep(wait)
                    last_err = HttpError(None, msg, url)
                    continue
                raise HttpError(None, msg, url)
        raise last_err or HttpError(None, "请求失败", url)

    def get_json(self, path: str, params: Optional[Dict[str, Any]] = None, *, label: str = "", auth: bool = True) -> Any:
        url = self.build_url(path, params)
        body, status = self._request(url, label=label, auth=auth)
        try:
            return json.loads(body.decode("utf-8", "replace"))
        except Exception as e:
            raise HttpError(status, f"响应不是合法 JSON：{e}", url)

    def get_text(self, url: str, *, label: str = "", auth: bool = True) -> str:
        body, _status = self._request(url, label=label, auth=auth, accept="text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8")
        return body.decode("utf-8", "replace")


# ---------------------------------------------------------------------------
# Inspector 基类：能力记录、用户合并、资料补全
# ---------------------------------------------------------------------------

SNAPSHOT_PRIORITY = [
    "web.doc.user", "web.doc.masterUser", "web.doc.last_editor",
    "web.actions.like.user", "web.actions.watch.user", "web.actions.follow.user",
    "web.comment.user", "web.comment.mention.user", "web.contributors",
    "v2.version.user", "v2.doc.user", "v2.doc.creator",
    "readers.pv_list.user", "readers.uv_list.user", "readers.context_users.user",
    "v2.group.member.user",
]


class InspectorBase:
    def __init__(
        self,
        ref: ArticleRef,
        client: HttpClient,
        *,
        max_pages: int = 10,
        enrich_users: bool = True,
        readers_mode: str = "auto",
        version_detail_count: int = 0,
        include_extra_actions: bool = True,
        group_stats: bool = False,
        group_members: bool = False,
        enrich_workers: int = DEFAULT_ENRICH_WORKERS,
        workers: int = 4,
        deadline: Optional[float] = None,
        progress: Optional[Any] = None,
    ) -> None:
        self.ref = ref
        self.client = client
        self.max_pages = max(1, int(max_pages))
        self.enrich_users = bool(enrich_users)
        self.readers_mode = readers_mode if readers_mode in ("auto", "on", "off") else "auto"
        self.version_detail_count = max(0, int(version_detail_count))
        self.include_extra_actions = bool(include_extra_actions)
        self.group_stats = bool(group_stats)
        self.group_members = bool(group_members)
        self.enrich_workers = max(1, min(int(enrich_workers), MAX_ENRICH_WORKERS))
        self.workers = max(1, min(int(workers), MAX_ENRICH_WORKERS))
        # 可选总时间预算截止点（time.monotonic() 时间戳）：临近/超过后跳过剩余可选的用户资料请求
        self.deadline: Optional[float] = None if deadline is None else float(deadline)
        self.progress_cb = progress
        # 组织空间站点（如 https://pkuschool.yuque.com），由 run() 从公开页面元数据解析
        self.org_host: Optional[str] = None

        # 多线程并发抓取时保护共享状态（用户表 / capabilities / 进度回调）
        self._lock = threading.RLock()
        self._emit_lock = threading.Lock()
        self._tls = threading.local()
        self.capabilities: List[Dict[str, Any]] = []
        self.users: Dict[int, Dict[str, Any]] = {}
        self._comment_stats: Dict[int, Dict[str, int]] = {}
        self._like_times: Dict[int, List[str]] = {}
        self._replied_to: Dict[int, int] = {}
        self._member_roles: Dict[int, str] = {}
        # 读者阅读统计（来自读者明细 pv_list / uv_list），供 finalize_users 写入用户档案
        self._reader_stats: Dict[int, Dict[str, Any]] = {}

        self.api_group = ref.group
        self.api_book = ref.book
        self.api_doc = ref.doc
        self.doc_id: Optional[int] = None
        self.book_id: Optional[int] = None

        self.client.referer = ref.canonical_url
        self.client.origin = f"{ref.scheme}://{ref.host}"

    def _deadline_exceeded(self) -> bool:
        return self.deadline is not None and time.monotonic() >= self.deadline

    # ---- 进度通知 ----
    def emit(self, message: str) -> None:
        if self.progress_cb:
            try:
                with self._emit_lock:
                    self.progress_cb(message)
            except Exception:
                pass

    # ---- 能力记录（并发任务内先写线程本地缓冲，再按任务顺序合并）----
    def _record_capability(self, cap: Dict[str, Any]) -> None:
        buf = getattr(self._tls, "cap_buffer", None)
        if buf is not None:
            buf.append(cap)
            return
        with self._lock:
            self.capabilities.append(cap)

    def _record_capabilities(self, caps: List[Dict[str, Any]]) -> None:
        if not caps:
            return
        buf = getattr(self._tls, "cap_buffer", None)
        if buf is not None:
            buf.extend(caps)
            return
        with self._lock:
            self.capabilities.extend(caps)

    def _task_capture_caps(self, fn: Any, args: Tuple[Any, ...], kwargs: Dict[str, Any]) -> Tuple[Any, List[Dict[str, Any]], Optional[BaseException]]:
        prev = getattr(self._tls, "cap_buffer", None)
        buf: List[Dict[str, Any]] = []
        self._tls.cap_buffer = buf
        err: Optional[BaseException] = None
        result: Any = None
        try:
            result = fn(*args, **kwargs)
        except BaseException as e:  # 交由调用线程按任务顺序重新抛出
            err = e
        finally:
            self._tls.cap_buffer = prev
        return result, buf, err

    def _run_parallel(self, tasks: List[Tuple[Any, Tuple[Any, ...], Dict[str, Any]]], max_workers: Optional[int] = None) -> List[Any]:
        """并发执行相互独立的只读任务；按传入顺序返回结果并合并 capabilities，保证输出确定性。"""
        if not tasks:
            return []
        if len(tasks) == 1:
            fn, args, kwargs = tasks[0]
            return [fn(*args, **kwargs)]
        workers = max(1, min(int(max_workers or self.workers), len(tasks)))
        if workers <= 1:
            return [fn(*args, **kwargs) for fn, args, kwargs in tasks]
        results: List[Any] = [None] * len(tasks)
        caps_by_idx: List[List[Dict[str, Any]]] = [[] for _ in tasks]
        errors: List[Optional[BaseException]] = [None] * len(tasks)
        with ThreadPoolExecutor(max_workers=workers, thread_name_prefix="yuque-fetch") as pool:
            future_map = {}
            for idx, (fn, args, kwargs) in enumerate(tasks):
                future_map[pool.submit(self._task_capture_caps, fn, args, kwargs)] = idx
            for fut in as_completed(future_map):
                idx = future_map[fut]
                try:
                    result, caps, err = fut.result()
                except BaseException as e:
                    result, caps, err = None, [], e
                results[idx] = result
                caps_by_idx[idx] = caps
                errors[idx] = err
        self._record_capabilities([cap for caps in caps_by_idx for cap in caps])
        for err in errors:
            if err is not None:
                raise err
        return results

    # ---- 能力记录 ----
    @staticmethod
    def _auto_count(data: Any) -> Optional[int]:
        if isinstance(data, list):
            return len(data)
        if isinstance(data, dict) and isinstance(data.get("data"), list):
            return len(data["data"])
        return None

    def _error_hint(self, path: str, err: HttpError) -> Optional[str]:
        status = err.status
        if status == 401:
            if path.startswith("/api/v2/"):
                if not self.client.token:
                    return "未配置 Token；请在页面或 .env 中填写语雀 Token。"
                return "Token 无效、已过期或缺少该接口所需 scope（如 statistic:read / group:read）；请到语雀「个人设置 → 令牌」补充权限。"
            if any(x in path for x in ("/pv_list", "/uv_list", "/context_users")):
                return ("读者明细接口需要浏览器登录会话 Cookie，且当前账号对文档有管理/更新权限（canViewReaders）；"
                        "仅凭公开 Token 无法读取。文章总阅读量可从官方 v2 文档详情的 read_count 字段获取。")
            return "接口返回 401 Unauthorized：当前凭据无权访问；可在高级选项中填写浏览器登录 Cookie（YUQUE_COOKIE）后重试。"
        if status == 403:
            return "接口返回 403 Forbidden：当前账号/Token 没有访问权限。"
        if status == 404:
            return "接口不存在或无权访问（语雀 Web API 为未公开接口，可能随版本变更）。"
        if status == 422:
            return "请求参数不被接口接受（接口参数可能已变更）。"
        if status == 429:
            return "触发限流，已自动重试；如仍失败请稍后再试。"
        return None

    def fetch_cap(
        self,
        label: str,
        path: str,
        params: Optional[Dict[str, Any]] = None,
        *,
        auth: bool = True,
        note: Optional[str] = None,
        required: bool = False,
        count_fn: Optional[Any] = None,
    ) -> Tuple[Any, Dict[str, Any]]:
        cap: Dict[str, Any] = {
            "label": label, "method": "GET", "path": path, "query": dict(params or {}),
            "ok": False, "http_status": None, "message": None, "count": None,
            "note": note, "hint": None,
        }
        self._record_capability(cap)
        try:
            data = self.client.get_json(path, params, label=label, auth=auth)
            cap["ok"] = True
            cap["http_status"] = 200
            cap["count"] = self._auto_count(data) if count_fn is None else count_fn(data)
            return data, cap
        except HttpError as e:
            cap["http_status"] = e.status
            cap["message"] = e.message
            cap["hint"] = self._error_hint(path, e)
            if required:
                raise
            return None, cap
        except Exception as e:  # 防御性：任何异常都降级为能力失败
            cap["message"] = f"处理响应出错：{e}"
            if required:
                raise
            return None, cap

    def fetch(self, label: str, path: str, params: Optional[Dict[str, Any]] = None, **kw: Any) -> Any:
        data, _cap = self.fetch_cap(label, path, params, **kw)
        return data

    # ---- 用户登记 ----
    def _ensure_user(self, uid: Any) -> Optional[Dict[str, Any]]:
        if not isinstance(uid, int) or isinstance(uid, bool):
            return None
        with self._lock:
            rec = self.users.get(uid)
            if rec is None:
                rec = {"id": uid, "sources": {}, "involvements": [], "enrich": {}}
                self.users[uid] = rec
            return rec

    def register_user(self, user_obj: Any, source: str, role: Optional[str] = None, detail: Optional[str] = None) -> Optional[Dict[str, Any]]:
        if not isinstance(user_obj, dict):
            return None
        uid = user_obj.get("id")
        if not isinstance(uid, int) or isinstance(uid, bool):
            return None
        if user_obj.get("type") in ("Group", "Book", "Doc", "Organization", "Repo", "Team"):
            return None
        with self._lock:
            rec = self._ensure_user(uid)
            if rec is None:
                return None
            rec["sources"][source] = user_obj
            if role:
                self.add_involvement(uid, role, detail, source)
            return rec

    def register_unknown_user(self, uid: Any, role: Optional[str] = None, detail: Optional[str] = None, source: Optional[str] = None) -> Optional[Dict[str, Any]]:
        with self._lock:
            rec = self._ensure_user(uid)
            if rec is None:
                return None
            if role:
                self.add_involvement(uid, role, detail, source)
            return rec

    def add_involvement(self, uid: Any, role: str, detail: Optional[str] = None, source: Optional[str] = None) -> None:
        with self._lock:
            rec = self._ensure_user(uid)
            if rec is None:
                return
            for inv in rec["involvements"]:
                if inv.get("role") == role and inv.get("detail") == detail:
                    if source and not inv.get("source"):
                        inv["source"] = source
                    return
            inv: Dict[str, Any] = {"role": role, "detail": detail}
            if source:
                inv["source"] = source
            rec["involvements"].append(inv)

    # ---- 用户资料补全（Web 只读接口）----
    def org_profile_base(self) -> Optional[str]:
        """组织内资料接口的站点基址（仅 https://*.yuque.com）。"""
        if not getattr(self.client, "cookie", None):
            return None
        return is_yuque_subdomain_host(self.org_host or "")

    def _enrich_one_user(self, uid: int, org_base: Optional[str]) -> Dict[str, Dict[str, Any]]:
        """单个用户的资料补全（只读 GET）；返回 {key: state}，供顺序/并发两种模式复用。"""
        out: Dict[str, Dict[str, Any]] = {}

        def skipped() -> Dict[str, Any]:
            return {"ok": False, "status": None, "message": "超过抓取时间预算，未查询", "skipped": True}

        for key, tmpl, label in ENRICH_ENDPOINTS:
            if self._deadline_exceeded():
                out[key] = skipped()
                continue
            path = tmpl.format(uid=uid)
            try:
                j = self.client.get_json(path, label=f"{label} · user {uid}")
                out[key] = {"ok": True, "data": unwrap(j)}
            except HttpError as e:
                out[key] = {"ok": False, "status": e.status, "message": e.message}
            except Exception as e:  # 防御性：任何异常都降级为单个用户字段缺失
                out[key] = {"ok": False, "status": None, "message": str(e)}
        if org_base:
            if self._deadline_exceeded():
                out[ORG_PROFILE_KEY] = skipped()
            else:
                url = f"{org_base}/api/users/{uid}/profile"
                try:
                    # auth=False：只携带 Cookie，不携带 Token；组织内资料（departments）只取决于登录会话
                    j = self.client.get_json(url, label=f"{ORG_PROFILE_LABEL} · user {uid}", auth=False)
                    out[ORG_PROFILE_KEY] = {"ok": True, "data": unwrap(j)}
                except HttpError as e:
                    out[ORG_PROFILE_KEY] = {"ok": False, "status": e.status, "message": e.message}
                except Exception as e:
                    out[ORG_PROFILE_KEY] = {"ok": False, "status": None, "message": str(e)}
        return out

    def enrich_all_users(self) -> None:
        if not self.users:
            return
        total = len(self.users)
        org_base = self.org_profile_base()
        if not self.enrich_users:
            for _key, tmpl, label in ENRICH_ENDPOINTS:
                self._record_capability({
                    "label": label, "method": "GET", "path": tmpl, "query": {}, "ok": False,
                    "http_status": None, "message": "未执行", "count": 0,
                    "note": "已禁用用户资料补全（--no-enrich-users / 页面选项）",
                    "hint": "启用后可获取公开的部门、职位、所在地、组织与团队信息。",
                })
            self._record_capability({
                "label": ORG_PROFILE_LABEL, "method": "GET", "path": "/api/users/{uid}/profile",
                "query": {}, "ok": False, "http_status": None, "message": "未执行", "count": 0,
                "note": "已禁用用户资料补全（--no-enrich-users / 页面选项）",
                "hint": "启用并配置登录 Cookie 后可读取组织内部门（departments，如「北大附中 - 高中部」）。",
            })
            return
        keys = [k for k, _, _ in ENRICH_ENDPOINTS] + ([ORG_PROFILE_KEY] if org_base else [])
        stats: Dict[str, Dict[str, Any]] = {
            k: {"ok": 0, "fail": 0, "skipped": 0, "status": None, "message": None, "errors": {}, "empty": 0} for k in keys
        }
        scope = "组织内部门/职位/所在地/组织/团队" if org_base else "公开资料（部门/职位/所在地/组织/团队）"
        uids = sorted(self.users)
        workers = max(1, min(self.enrich_workers, total))
        self.emit(f"补全 {total} 位用户的{scope}（{workers} 路并发只读 GET）…")
        skipped_notice = False

        def record(uid: int, results: Dict[str, Dict[str, Any]]) -> None:
            nonlocal skipped_notice
            self.users[uid].setdefault("enrich", {}).update(results)
            if not skipped_notice and any(state.get("skipped") for state in results.values()):
                skipped_notice = True
                self.emit("已接近函数时间上限，跳过剩余用户资料补全并生成报告…")
            for key, state in results.items():
                s = stats[key]
                if state.get("skipped"):
                    s["skipped"] += 1
                elif state.get("ok"):
                    s["ok"] += 1
                    if key == ORG_PROFILE_KEY and not org_profile_has_fields(state.get("data")):
                        s["empty"] += 1
                else:
                    s["fail"] += 1
                    st = str(state.get("status") or "network")
                    s["errors"][st] = s["errors"].get(st, 0) + 1
                    if s["status"] is None:
                        s["status"] = state.get("status")
                        s["message"] = state.get("message")

        started = time.monotonic()
        last_emit = started

        def report(done: int) -> None:
            nonlocal last_emit
            now = time.monotonic()
            if done < total and now - last_emit < 0.8:
                return
            last_emit = now
            elapsed = max(0.001, now - started)
            pct = int(done * 100 / total)
            rate = done / elapsed
            rate_text = f"{rate:.1f}" if rate < 10 else f"{rate:.0f}"
            msg = f"补全用户资料 {done}/{total}（{pct}%）· {rate_text} 人/秒"
            if done < total and rate > 0:
                remain = (total - done) / rate
                if remain >= 1:
                    msg += f" · 预计剩余 {int(round(remain))}s"
            self.emit(msg + " …")

        done = 0
        if workers <= 1:
            for uid in uids:
                record(uid, self._enrich_one_user(uid, org_base))
                done += 1
                report(done)
        else:
            # 只读 GET 并发补全（默认 24 路 + HTTP 长连接复用），显著缩短 1000+ 用户的等待时间
            with ThreadPoolExecutor(max_workers=workers, thread_name_prefix="yuque-enrich") as pool:
                future_map = {pool.submit(self._enrich_one_user, uid, org_base): uid for uid in uids}
                for fut in as_completed(future_map):
                    uid = future_map[fut]
                    try:
                        results = fut.result()
                    except Exception as e:
                        results = {k: {"ok": False, "status": None, "message": str(e)} for k in keys}
                    record(uid, results)
                    done += 1
                    report(done)
        for key, tmpl, label in ENRICH_ENDPOINTS:
            s = stats[key]
            calls = s["ok"] + s["fail"]
            skipped = s["skipped"]
            note = f"按用户 ID 逐个查询（共 {calls} 次）：成功 {s['ok']}，失败 {s['fail']}"
            if skipped:
                note += f"，因时间预算跳过 {skipped} 次"
            cap = {
                "label": label, "method": "GET", "path": tmpl, "query": {},
                "ok": s["ok"] > 0 and s["fail"] == 0 and skipped == 0,
                "http_status": 200 if s["ok"] > 0 else s["status"],
                "message": s["message"] if s["fail"] and not s["ok"] else None,
                "count": s["ok"],
                "note": note,
                "hint": None,
            }
            if s["fail"] and s["ok"]:
                cap["hint"] = f"部分用户查询失败 {s['errors']}，详见各用户 enrichment_errors。"
            elif s["fail"] and not s["ok"]:
                cap["hint"] = self._error_hint(tmpl, HttpError(s["status"], s["message"] or ""))
            elif skipped:
                cap["message"] = f"已接近函数时间上限，跳过 {skipped} 次用户资料查询"
                cap["hint"] = "Vercel 函数有执行时长上限；可重试、取消勾选“补全用户资料”，或提高 maxDuration / 时间预算。"
            self._record_capability(cap)
        if org_base:
            s = stats[ORG_PROFILE_KEY]
            calls = s["ok"] + s["fail"]
            skipped = s["skipped"]
            note = f"需登录 Cookie；按用户 ID 逐个查询（共 {calls} 次）：成功 {s['ok']}，失败 {s['fail']}"
            if skipped:
                note += f"，因时间预算跳过 {skipped} 次"
            cap = {
                "label": ORG_PROFILE_LABEL, "method": "GET",
                "path": f"{org_base}/api/users/{{uid}}/profile", "query": {},
                "ok": s["ok"] > 0 and s["fail"] == 0 and skipped == 0,
                "http_status": 200 if s["ok"] > 0 else s["status"],
                "message": s["message"] if s["fail"] and not s["ok"] else None,
                "count": s["ok"],
                "note": note,
                "hint": None,
            }
            if s["fail"] and s["ok"]:
                cap["hint"] = f"部分用户组织内资料查询失败 {s['errors']}，详见各用户 enrichment_errors。"
            elif s["fail"] and not s["ok"]:
                cap["hint"] = self._error_hint("/api/users/{uid}/profile", HttpError(s["status"], s["message"] or ""))
            elif skipped:
                cap["message"] = f"已接近函数时间上限，跳过 {skipped} 次组织内资料查询"
                cap["hint"] = "Vercel 函数有执行时长上限；可重试、取消勾选“补全用户资料”，或提高 maxDuration / 时间预算。"
            elif s["ok"] and s["empty"] == s["ok"]:
                cap["hint"] = "接口均返回 HTTP 200，但没有任何用户返回组织字段：Cookie 可能已失效/未登录，或这些用户都不属于当前组织。"
            elif s["empty"]:
                cap["note"] += f"；其中 {s['empty']} 位未返回组织字段（可能非本组织成员）"
            if skipped and s["empty"] and not (s["fail"] and not s["ok"]):
                cap["note"] += f"；其中 {s['empty']} 位未返回组织字段（可能非本组织成员）"
            self._record_capability(cap)
        elif not getattr(self.client, "cookie", None):
            self._record_capability({
                "label": ORG_PROFILE_LABEL, "method": "GET", "path": "/api/users/{uid}/profile",
                "query": {}, "ok": False, "http_status": None, "message": "未尝试", "count": None,
                "note": "未配置登录 Cookie；语雀只在登录会话中返回组织内部门 departments（如「北大附中 - 高中部」），公开 Token 不返回",
                "hint": "在「高级选项 → Cookie」或环境变量 YUQUE_COOKIE 中填写浏览器 Cookie 后重试。",
            })
        else:
            self._record_capability({
                "label": ORG_PROFILE_LABEL, "method": "GET", "path": "/api/users/{uid}/profile",
                "query": {}, "ok": False, "http_status": None, "message": "未尝试", "count": None,
                "note": "已配置 Cookie，但未能从公开页面确定组织站点域名（window.appData 缺少 organization.host）",
                "hint": "确认链接属于组织空间（如 https://pkuschool.yuque.com/...），或检查公开页面是否可访问。",
            })

    # ---- 用户合并与最终字段解析 ----
    def _ordered_sources(self, rec: Dict[str, Any]) -> List[str]:
        srcs = rec.get("sources") or {}
        out = [s for s in SNAPSHOT_PRIORITY if s in srcs]
        out += [s for s in sorted(srcs) if s not in out and not s.startswith("readers.")]
        out += [s for s in sorted(srcs) if s not in out]
        return out

    def _pick_field(self, rec: Dict[str, Any], key: str, allow_empty: bool = False) -> Tuple[Any, Optional[str]]:
        for src in self._ordered_sources(rec):
            obj = rec["sources"].get(src)
            if not isinstance(obj, dict):
                continue
            v = obj.get(key)
            if v is None:
                continue
            if isinstance(v, str) and not v.strip() and not allow_empty:
                continue
            return v, src
        return None, None

    def _pick_avatar(self, rec: Dict[str, Any]) -> Tuple[Optional[str], Optional[str]]:
        fallback: Tuple[Optional[str], Optional[str]] = (None, None)
        for src in self._ordered_sources(rec):
            obj = rec["sources"].get(src)
            if not isinstance(obj, dict):
                continue
            v = obj.get("avatar_url") or obj.get("avatar")
            if isinstance(v, str) and v.strip():
                if "/anonymous/" in v:
                    if fallback[0] is None:
                        fallback = (v, src)
                else:
                    return v, src
        return fallback

    @staticmethod
    def _role_weight(rec: Dict[str, Any]) -> int:
        best = 0
        for inv in rec.get("involvements", []):
            role = inv.get("role") or ""
            for prefix, w in ROLE_WEIGHTS:
                if prefix in role and w > best:
                    best = w
        return best

    def finalize_users(self) -> List[Dict[str, Any]]:
        result: List[Dict[str, Any]] = []
        for uid, rec in self.users.items():
            sources = rec.get("sources") or {}
            ordered = self._ordered_sources(rec)

            login, login_src = self._pick_field(rec, "login")
            name, name_src = self._pick_field(rec, "name")
            avatar, avatar_src = self._pick_avatar(rec)
            description, desc_src = self._pick_field(rec, "description", allow_empty=True)
            public_val, _ = self._pick_field(rec, "public")
            created_at, created_src = self._pick_field(rec, "created_at")
            updated_at, updated_src = self._pick_field(rec, "updated_at")
            work_id, _ = self._pick_field(rec, "work_id")
            org_id, _ = self._pick_field(rec, "organization_id")
            account_status, _ = self._pick_field(rec, "status")
            is_paid, _ = self._pick_field(rec, "isPaid")
            if is_paid is None:
                is_paid, _ = self._pick_field(rec, "is_paid")
            member_level, _ = self._pick_field(rec, "member_level")

            enrich = rec.get("enrich") or {}
            p_state = enrich.get("profile") or {}
            profile = p_state.get("data") if p_state.get("ok") and isinstance(p_state.get("data"), dict) else None
            op_state = enrich.get(ORG_PROFILE_KEY) or {}
            org_profile_raw = op_state.get("data") if op_state.get("ok") and isinstance(op_state.get("data"), dict) else None
            org_profile = org_profile_raw if (org_profile_raw is not None and org_profile_has_fields(org_profile_raw)) else None

            # 兼容旧/其它来源里的内嵌 profile 信息
            snap_profile: Dict[str, Any] = {}
            if profile is None and org_profile is None:
                for src in ordered:
                    p = (sources.get(src) or {}).get("profile")
                    if isinstance(p, dict) and any(p.get(k) is not None for k in ("department", "job_title", "location")):
                        snap_profile = p
                        break

            # ---- 部门（支持多部门）：
            # 1) 组织空间 profile.departments（需登录 Cookie）为完整路径列表，例如
            #    ["北大附中", "北大附中-教师-高中部"]；
            # 2) 公开 profile.department（公开 Token 下通常为 null）；
            # 3) 快照内嵌 profile / organizations/groups 原始字段兜底。
            alt_depts: List[str] = []
            like_snap = sources.get("web.actions.like.user")
            if isinstance(like_snap, dict) and like_snap.get("organizationUser"):
                alt_depts += deep_find_strings(like_snap.get("organizationUser"), ("department", "department_name", "departmentName", "dept_name"))
            for key in ("organizations", "groups"):
                st = enrich.get(key) or {}
                if st.get("ok") and st.get("data"):
                    alt_depts += deep_find_strings(st.get("data"), ("department", "department_name", "departmentName", "dept_name"))
            alt_depts = [d for d in alt_depts if d]

            depts: List[str] = []
            dept_source: Optional[str] = None
            if org_profile is not None:
                od = clean_department_list(org_profile.get("departments"))
                if od:
                    depts, dept_source = od, "web.org_profile.departments"
                else:
                    ods = org_profile.get("department")
                    if isinstance(ods, str) and ods.strip():
                        depts, dept_source = [ods.strip()], "web.org_profile.department"
            if not depts and profile is not None:
                pd0 = profile.get("department")
                if isinstance(pd0, str) and pd0.strip():
                    depts, dept_source = [pd0.strip()], "web.profile.department"
            if not depts and snap_profile:
                pd0 = snap_profile.get("department")
                if isinstance(pd0, str) and pd0.strip():
                    depts, dept_source = [pd0.strip()], "用户快照内嵌 profile.department"
            if not depts and alt_depts:
                depts, dept_source = [alt_depts[0]], "organizations/groups 原始字段"

            dept_note: Optional[str] = None
            if depts:
                dept_status = "known"
            elif op_state and not op_state.get("ok"):
                dept_status = "unknown"
                dept_source = "web.org_profile.departments"
                dept_note = f"组织内资料查询失败：{op_state.get('message') or op_state.get('status') or '未知错误'}"
            elif op_state.get("ok"):
                dept_source = "web.org_profile.departments"
                if org_profile is not None:
                    if org_profile.get("isPublicUser") is True and not org_profile.get("orgName"):
                        dept_status = "unknown"
                        dept_note = "组织内资料仅返回公开用户信息（非本组织成员或未公开组织资料）"
                    else:
                        dept_status = "not_filled"
                        dept_note = "组织内资料返回的 departments 为空（用户未填写部门或未加入部门）"
                else:
                    dept_status = "unknown"
                    dept_note = "组织内资料未返回部门字段（Cookie 可能未生效或已过期）"
            elif profile is not None:
                # 公开资料接口（无 Cookie）不返回组织内部门，不能据此断言“未填写”
                dept_status = "unknown"
                dept_source = "web.profile.department"
                if profile.get("department") is None:
                    dept_note = "公开资料未提供部门；组织内部门（如「北大附中 - 高中部」）需配置登录 Cookie 后读取"
                else:
                    dept_note = "公开资料返回的部门为空；组织内部门（如「北大附中 - 高中部」）需配置登录 Cookie 后读取"
            elif snap_profile:
                dept_status = "unknown"
                dept_source = "用户快照内嵌 profile.department"
                dept_note = "用户快照内嵌 profile 未提供部门；组织内部门（如「北大附中 - 高中部」）需配置登录 Cookie 后读取"
            else:
                dept_status = "unknown"
                dept_source = "web.profile.department"
                if not self.enrich_users:
                    dept_note = "未查询用户资料（已禁用用户资料补全）"
                elif p_state:
                    dept_note = f"查询失败：{p_state.get('message') or p_state.get('status') or '未知错误'}"
                else:
                    dept_note = "无公开资料接口数据"

            dept_value: Optional[str] = depts[0] if depts else None
            dept_display = [fmt_department(d) for d in depts]

            # 职位 / 所在地 / 简介 / 组织内名称：组织内资料（Cookie）优先，其次公开资料
            profile_objs = [x for x in (org_profile, profile, snap_profile) if isinstance(x, dict) and x]
            job_title: Optional[str] = None
            for src_obj in profile_objs:
                jt_val = src_obj.get("job_title")
                if isinstance(jt_val, str) and jt_val.strip():
                    job_title = jt_val.strip()
                    break
            if job_title is None and profile_objs:
                job_title = ""
            location = first_val(
                org_profile.get("location") if isinstance(org_profile, dict) else None,
                profile.get("location") if isinstance(profile, dict) else None,
                snap_profile.get("location") if snap_profile else None,
            )
            org_name: Optional[str] = None
            if isinstance(org_profile, dict):
                on_val = first_val(org_profile.get("orgName"), org_profile.get("name"))
                if isinstance(on_val, str) and on_val.strip():
                    org_name = on_val.strip()
            if not (isinstance(description, str) and description.strip()):
                for cand_src, cand_val in (
                    ("web.org_profile.description", org_profile.get("description") if isinstance(org_profile, dict) else None),
                    ("web.profile.description", profile.get("description") if isinstance(profile, dict) else None),
                    ("snap.profile.description", snap_profile.get("description") if snap_profile else None),
                ):
                    if isinstance(cand_val, str) and cand_val.strip():
                        description, desc_src = cand_val.strip(), cand_src
                        break

            following = first_not_none(
                profile.get("following_count") if profile else None,
                self._pick_field(rec, "following_count")[0],
            )
            followers = first_not_none(
                profile.get("followers_count") if profile else None,
                self._pick_field(rec, "followers_count")[0],
            )

            orgs_state = enrich.get("organizations") or {}
            groups_state = enrich.get("groups") or {}
            orgs_data = orgs_state.get("data") if orgs_state.get("ok") else None
            groups_data = groups_state.get("data") if groups_state.get("ok") else None

            enrichment_errors: Dict[str, str] = {}
            for k, v in enrich.items():
                if isinstance(v, dict) and not v.get("ok"):
                    enrichment_errors[k] = f"HTTP {v.get('status')}: {v.get('message')}" if v.get("status") else str(v.get("message"))

            reader_stat = self._reader_stats.get(uid) or {}
            involvements = list(rec.get("involvements") or [])
            roles: List[str] = []
            for inv in involvements:
                r = inv.get("role")
                if r and r not in roles:
                    roles.append(r)

            url = f"https://www.yuque.com/{login}" if login else None
            field_sources = {k: v for k, v in {
                "login": login_src, "name": name_src, "avatar_url": avatar_src,
                "description": desc_src, "account_created_at": created_src,
                "account_updated_at": updated_src, "department": dept_source,
                "departments": dept_source if depts else None,
            }.items() if v}
            sources_out = {k: sources[k] for k in ordered if k in sources}
            if isinstance(org_profile, dict) and org_profile_has_fields(org_profile):
                sources_out["web.org_profile"] = org_profile
            result.append({
                "id": uid,
                "login": login,
                "name": name,
                "display_name": name or (f"@{login}" if login else f"未知用户（ID {uid}）"),
                "url": url,
                "avatar_url": avatar,
                "description": description,
                "department": dept_value,
                "departments": depts,
                "departments_display": dept_display,
                "department_status": dept_status,
                "department_note": dept_note,
                "department_source": dept_source,
                "org_name": org_name,
                "job_title": job_title,
                "location": location,
                "following_count": following,
                "followers_count": followers,
                "account_created_at": created_at,
                "account_updated_at": updated_at,
                "work_id": work_id,
                "organization_id": org_id,
                "public": public_val,
                "account_status": account_status,
                "is_paid": is_paid,
                "member_level": member_level,
                "team_role": self._member_roles.get(uid),
                # 阅读情况（需登录 Cookie 的读者明细；无数据时为 None）
                "last_read_at": reader_stat.get("last_read_at"),
                "first_read_at": reader_stat.get("first_read_at"),
                "visit_count": reader_stat.get("visit_count"),
                "last_read_source": reader_stat.get("last_read_source"),
                "roles": roles,
                "involvement_summary": "、".join(roles),
                "involvements": involvements,
                "organizations": orgs_data,
                "groups": groups_data,
                "enrichment_errors": enrichment_errors,
                "field_sources": field_sources,
                "sources": sources_out,
            })
        result.sort(key=lambda u: (-self._role_weight_by_user(u), -len(u.get("involvements") or []), u["id"]))
        return result

    @staticmethod
    def _role_weight_by_user(u: Dict[str, Any]) -> int:
        best = 0
        for inv in u.get("involvements", []):
            role = inv.get("role") or ""
            for prefix, w in ROLE_WEIGHTS:
                if prefix in role and w > best:
                    best = w
        return best


# ---------------------------------------------------------------------------
# Inspector：编排全部只读采集流程
# ---------------------------------------------------------------------------

class YuqueError(Exception):
    pass


class Inspector(InspectorBase):
    # ---- 公开页面 ----
    def _fetch_page(self, candidates: List[str]) -> Optional[Dict[str, Any]]:
        label = "公开页面 · window.appData（组织/团队/知识库/文档元数据）"
        cap: Dict[str, Any] = {
            "label": label, "method": "GET", "path": candidates[0], "query": {}, "ok": False,
            "http_status": None, "message": None, "count": None, "note": None, "hint": None,
        }
        self._record_capability(cap)
        for url in candidates:
            try:
                text = self.client.get_text(url, label="公开页面 HTML", auth=False)
                cap["path"] = url
                cap["http_status"] = 200
                data = extract_appdata(text)
                if data is None:
                    cap["ok"] = False
                    cap["message"] = "页面可访问，但未找到 window.appData（页面结构可能变更，或需要登录）"
                    continue
                cap["ok"] = True
                cap["message"] = None
                cap["count"] = len(text)
                return {"appdata": data, "page_url": url, "html_len": len(text)}
            except HttpError as e:
                cap["http_status"] = e.status
                cap["message"] = e.message
        cap["hint"] = "公开页面无法解析；如果文档为私密文档，请配置有效 Token（官方 v2 接口）。"
        return None

    # ---- 历史版本 ----
    def _collect_versions(self, doc_id: int) -> Dict[str, Any]:
        section: Dict[str, Any] = {
            "ok": False, "count": 0, "items": [], "details": [],
            "note": "官方 v2 接口最多返回最近 100 个已发布版本；按发布时间倒序（最新在前）。",
        }
        resp = self.fetch(
            "官方 v2 · 历史版本列表", "/api/v2/doc_versions", params={"doc_id": doc_id},
            note="官方 v2 接口；需要 Token",
        )
        if resp is None:
            return section
        vers = as_list(resp)
        section["ok"] = True
        section["count"] = len(vers)
        per_user: Dict[int, Dict[str, Any]] = {}
        for v in vers:
            if not isinstance(v, dict):
                continue
            u = v.get("user") if isinstance(v.get("user"), dict) else None
            if u:
                self.register_user(u, "v2.version.user")
            uid = v.get("user_id")
            if not isinstance(uid, int) and u:
                uid = u.get("id")
            if isinstance(uid, int):
                d = per_user.setdefault(uid, {"count": 0, "min": None, "max": None})
                d["count"] += 1
                ts = v.get("created_at")
                if ts:
                    if d["min"] is None or str(ts) < str(d["min"]):
                        d["min"] = ts
                    if d["max"] is None or str(ts) > str(d["max"]):
                        d["max"] = ts
            section["items"].append({
                "id": v.get("id"), "doc_id": v.get("doc_id"), "slug": v.get("slug"),
                "title": v.get("title"), "user_id": uid, "created_at": v.get("created_at"),
                "user": {k: u.get(k) for k in ("id", "login", "name", "avatar_url") if k in (u or {})} if u else None,
            })
        for uid, d in per_user.items():
            detail = f"发布 {d['count']} 个版本"
            if d.get("min") and d.get("max"):
                detail += f"（{fmt_date(d['min'])} 至 {fmt_date(d['max'])}）"
            self.add_involvement(uid, "历史版本发布者", detail, "v2.doc_versions")
        n = min(self.version_detail_count, len(section["items"]))
        vids = [section["items"][idx].get("id") for idx in range(n)]
        vids = [vid for vid in vids if vid is not None]
        if vids:
            self.emit(f"并发抓取历史版本详情（共 {len(vids)} 个）…")
            detail_responses = self._run_parallel([
                (
                    self.fetch,
                    (f"官方 v2 · 历史版本详情 #{vid}", f"/api/v2/doc_versions/{vid}"),
                    {"note": "官方 v2 接口；需要 Token"},
                )
                for vid in vids
            ])
            for r in detail_responses:
                d = unwrap(r)
                if isinstance(d, dict):
                    du = d.get("user") if isinstance(d.get("user"), dict) else {}
                    section["details"].append({
                        "id": d.get("id"), "title": d.get("title"), "user_id": d.get("user_id"),
                        "created_at": d.get("created_at"), "format": d.get("format"),
                        "body_md": d.get("body_md"), "body_html": d.get("body_html"),
                        "user": {k: du.get(k) for k in ("id", "login", "name") if k in du},
                    })
        return section

    # ---- 评论 ----
    @staticmethod
    def _parse_mentions(comment: Dict[str, Any]) -> List[Any]:
        out: List[Any] = []
        raw = comment.get("mention")

        def walk(x: Any) -> None:
            if isinstance(x, dict):
                uid = x.get("id")
                if isinstance(uid, int) and not isinstance(uid, bool) and ("login" in x or "name" in x or x.get("type") == "User"):
                    out.append(x)
                    return
                for v in x.values():
                    walk(v)
            elif isinstance(x, list):
                for v in x:
                    walk(v)
            elif isinstance(x, int) and not isinstance(x, bool):
                out.append(x)

        if raw:
            walk(raw)
        return out

    def _collect_comments(self, doc_id: int, book_id: Optional[int]) -> Dict[str, Any]:
        items: List[Any] = []
        first_ok = False
        page = 1
        while page <= self.max_pages:
            label = "Web · 评论列表" if page == 1 else f"Web · 评论列表（第 {page} 页）"
            params = {
                "commentable_type": "Doc", "commentable_id": doc_id,
                "book_id": book_id, "limit": 100, "page": page,
            }
            j = self.fetch(label, "/api/comments", params, note="Web 只读接口（未公开）")
            if j is None:
                break
            if page == 1:
                first_ok = True
            batch = unwrap(j)
            if not isinstance(batch, list):
                break
            items.extend(batch)
            if len(batch) < 100:
                break
            page += 1
        derived: List[Dict[str, Any]] = []
        for c in items:
            if not isinstance(c, dict):
                continue
            cid = c.get("id")
            u = c.get("user") if isinstance(c.get("user"), dict) else None
            uid = c.get("user_id") if isinstance(c.get("user_id"), int) else (u or {}).get("id")
            if u:
                self.register_user(u, "web.comment.user")
            if isinstance(uid, int):
                st = self._comment_stats.setdefault(uid, {"total": 0, "replies": 0})
                st["total"] += 1
                if c.get("parent_id"):
                    st["replies"] += 1
            tuid = c.get("to_user_id")
            if isinstance(tuid, int):
                self._replied_to[tuid] = self._replied_to.get(tuid, 0) + 1
                self._ensure_user(tuid)
            mention_ids: List[int] = []
            for m in self._parse_mentions(c):
                role, detail = "评论中被提及", f"评论 #{cid}"
                if isinstance(m, dict) and isinstance(m.get("id"), int):
                    mid = m.get("id")
                    if "login" in m or "name" in m or m.get("type") == "User":
                        self.register_user(m, "web.comment.mention.user", role, detail)
                    else:
                        self.register_unknown_user(mid, role, detail)
                    mention_ids.append(mid)
                elif isinstance(m, int):
                    self.register_unknown_user(m, role, detail)
                    mention_ids.append(m)
            ex = extract_content(c.get("body") or "")
            derived.append({
                "id": cid, "root_id": c.get("root_id"), "parent_id": c.get("parent_id"),
                "user_id": uid, "to_user_id": tuid, "created_at": c.get("created_at"),
                "updated_at": c.get("updated_at"), "likes_count": c.get("likes_count"),
                "status": c.get("status"), "deleted_at": c.get("deleted_at"),
                "mentions": mention_ids, "text": ex["text"], "links": ex["links"], "raw": c,
            })
        for uid, st in self._comment_stats.items():
            detail = f"发表 {st['total']} 条评论"
            if st["replies"]:
                detail += f"（其中 {st['replies']} 条为回复）"
            self.add_involvement(uid, "评论者", detail, "web.comments")
        for uid, n in self._replied_to.items():
            self.add_involvement(uid, "被回复", f"在评论区被回复 {n} 次", "web.comments")
        return {"ok": first_ok, "count": len(derived), "items": derived}

    # ---- 点赞 / watch / follow ----
    def _collect_one_action(self, doc_id: int, action: str) -> Tuple[bool, List[Dict[str, Any]]]:
        role_names = {"watch": "Watch 用户（action=watch）", "follow": "Follow 用户（action=follow）"}
        items: List[Any] = []
        ok = False
        offset = 0
        for page in range(1, self.max_pages + 1):
            label = f"Web · 互动用户列表（action_type={action}）" if page == 1 else f"Web · 互动用户列表（action_type={action}，第 {page} 页）"
            params: Dict[str, Any] = {
                "target_type": "Doc", "target_id": doc_id, "action_type": action, "limit": 100,
            }
            if offset:
                params["offset"] = offset
            j = self.fetch(label, "/api/actions/users", params, note="Web 只读接口（未公开）")
            if j is None:
                break
            if page == 1:
                ok = True
            batch = j.get("data") if isinstance(j, dict) else None
            if not isinstance(batch, list):
                break
            items.extend(batch)
            has_more = bool((j.get("meta") or {}).get("hasMore")) if isinstance(j, dict) else False
            if not has_more or not batch:
                break
            offset += len(batch)
        compact: List[Dict[str, Any]] = []
        for it in items:
            if not isinstance(it, dict):
                continue
            uid = it.get("id")
            if not isinstance(uid, int):
                continue
            self.register_user(it, f"web.actions.{action}.user")
            ts = it.get("action_created_at")
            if action == "like":
                self._like_times.setdefault(uid, [])
                if ts:
                    self._like_times[uid].append(ts)
            else:
                self.add_involvement(uid, role_names.get(action, action), None, f"web.actions.{action}")
            compact.append({"id": uid, "login": it.get("login"), "name": it.get("name"), "action_created_at": ts})
        return ok, compact

    def _collect_actions(self, doc_id: int) -> Dict[str, Dict[str, Any]]:
        out: Dict[str, Dict[str, Any]] = {}
        actions = ["like"] + (["watch", "follow"] if self.include_extra_actions else [])
        # 三种互动类型相互独立，并发抓取；每一项内部仍按页顺序分页（offset 依赖上一页）
        results = self._run_parallel([
            (self._collect_one_action, (doc_id, action), {}) for action in actions
        ])
        for action, (ok, compact) in zip(actions, results):
            out[action] = {"ok": ok, "count": len(compact), "items": compact}
        for uid, times in self._like_times.items():
            detail = f"点赞时间：{fmt_time(max(times))}（北京时间）" if times else None
            self.add_involvement(uid, "点赞者", detail, "web.actions.like")
        return out

    # ---- 读者明细（pv_list / uv_list / context_users）----
    @staticmethod
    def _reader_entry(raw_item: Any) -> Optional[Dict[str, Any]]:
        """把 pv_list / uv_list 的一条访问记录规范化为 {uid, name, login, ts}。"""
        if not isinstance(raw_item, dict):
            return None
        u = raw_item.get("user") if isinstance(raw_item.get("user"), dict) else {}
        raw_uid = raw_item.get("user_id")
        if not isinstance(raw_uid, int) or isinstance(raw_uid, bool):
            raw_uid = u.get("id")
        uid = raw_uid if isinstance(raw_uid, int) and not isinstance(raw_uid, bool) else None
        ts = first_val(
            raw_item.get("updated_at"), raw_item.get("visited_at"),
            raw_item.get("created_at"), raw_item.get("read_at"),
        )
        if not isinstance(ts, str):
            ts = None
        name = first_val(u.get("name"), raw_item.get("name"))
        login = first_val(u.get("login"), raw_item.get("login"))
        return {
            "uid": uid,
            "name": name if isinstance(name, str) else None,
            "login": login if isinstance(login, str) else None,
            "ts": ts,
        }

    def _fetch_reader_endpoint(self, doc_id: int, book_id: Optional[int], name: str, label: str, note: str) -> Tuple[Any, Dict[str, Any]]:
        return self.fetch_cap(label, f"/api/docs/{doc_id}/{name}", {"book_id": book_id}, note=note)

    def _collect_readers(self, doc_id: int, book_id: Optional[int]) -> Dict[str, Any]:
        result: Dict[str, Any] = {
            "attempted": False, "endpoints": {}, "extracted_users": [],
            "visits": [], "visitors": [], "summary": {},
        }
        names = [("pv_list", "Web · 读者明细 pv_list"), ("uv_list", "Web · 读者明细 uv_list"), ("context_users", "Web · 读者明细 context_users")]
        should = self.readers_mode == "on" or (self.readers_mode == "auto" and (self.client.token or self.client.cookie))
        if not should:
            for name, label in names:
                note = "readers_mode=auto 且未提供 Token/Cookie" if self.readers_mode == "auto" else "已禁用读者明细探测"
                hint = "提供 Token 或登录 Cookie 后会自动尝试。"
                self._record_capability({
                    "label": label, "method": "GET", "path": f"/api/docs/{{id}}/{name}",
                    "query": {"book_id": book_id}, "ok": False, "http_status": None,
                    "message": "未尝试", "count": None, "note": note, "hint": hint,
                })
                result["endpoints"][name] = {"ok": False, "status": None, "message": "未尝试", "hint": hint}
            result["summary"] = {
                "pv": None, "uv": None, "visit_records": 0, "visitor_count": 0,
                "visitors_in_pv": 0, "visitors_only_in_uv": 0,
                "pv_records_truncated": False, "first_read_at": None, "last_read_at": None,
            }
            return result
        result["attempted"] = True
        self.emit("并发探测读者明细接口（pv_list / uv_list / context_users）…")
        note = "Web 只读接口（未公开）；需要登录会话 Cookie 且具备文档管理/更新权限"
        pv_total: Optional[int] = None
        uv_total: Optional[int] = None
        pv_raw: List[Any] = []
        uv_raw: List[Any] = []
        context_user_ids: List[int] = []
        fetched = self._run_parallel([
            (self._fetch_reader_endpoint, (doc_id, book_id, name, label, note), {})
            for name, label in names
        ])
        for (name, _label), (j, cap) in zip(names, fetched):
            entry: Dict[str, Any] = {
                "ok": bool(cap.get("ok")), "status": cap.get("http_status"),
                "message": cap.get("message"), "hint": cap.get("hint"),
            }
            if j is not None:
                data = unwrap(j)
                users = deep_extract_users(j)
                entry["extracted_users"] = len(users)
                entry["raw"] = data
                for u in users:
                    self.register_user(u, f"readers.{name}.user", None, None)
                    result["extracted_users"].append({"id": u.get("id"), "login": u.get("login"), "name": u.get("name"), "source": name})
                if name == "pv_list" and isinstance(data, dict):
                    if isinstance(data.get("pv"), int) and not isinstance(data.get("pv"), bool):
                        pv_total = data.get("pv")
                    if isinstance(data.get("recentVisitHistory"), list):
                        pv_raw = data.get("recentVisitHistory")
                elif name == "uv_list" and isinstance(data, dict):
                    if isinstance(data.get("uv"), int) and not isinstance(data.get("uv"), bool):
                        uv_total = data.get("uv")
                    if isinstance(data.get("recentVisitors"), list):
                        uv_raw = data.get("recentVisitors")
                elif name == "context_users" and isinstance(data, list):
                    context_user_ids = [u["id"] for u in users if isinstance(u.get("id"), int)]
            result["endpoints"][name] = entry

        # ---- pv_list.recentVisitHistory → 阅读事件时间线（按阅读时间倒序，最新在前）----
        pv_entries: List[Dict[str, Any]] = []
        for it in pv_raw:
            e = self._reader_entry(it)
            if e is not None and e["ts"]:
                pv_entries.append(e)
        # Python 排序稳定：同一时间的多条记录保持接口原始顺序
        pv_entries.sort(key=lambda e: iso_timestamp(e["ts"]), reverse=True)

        visits: List[Dict[str, Any]] = []
        pv_by_uid: Dict[int, Dict[str, Any]] = {}
        for e in pv_entries:
            visits.append({
                "user_id": e["uid"],
                "name": e["name"],
                "login": e["login"],
                "read_at": e["ts"],
                "read_at_beijing": fmt_time(e["ts"]),
                "source": "pv_list",
            })
            uid = e["uid"]
            if uid is None:
                continue
            st = pv_by_uid.get(uid)
            if st is None:
                pv_by_uid[uid] = {
                    "visit_count": 1, "first_read_at": e["ts"], "last_read_at": e["ts"],
                    "name": e["name"], "login": e["login"],
                }
            else:
                st["visit_count"] += 1
                # 倒序遍历：后续条目更早，因此不断把 first_read_at 往前提
                st["first_read_at"] = e["ts"]
                if not st.get("name") and e["name"]:
                    st["name"] = e["name"]
                if not st.get("login") and e["login"]:
                    st["login"] = e["login"]

        # ---- uv_list.recentVisitors → 读者名单与最近访问时间（含不在 pv_list 最近记录中的更早读者）----
        uv_by_uid: Dict[int, Dict[str, Any]] = {}
        for it in uv_raw:
            e = self._reader_entry(it)
            if e is None or e["uid"] is None:
                continue
            prev = uv_by_uid.get(e["uid"])
            if prev is None or iso_timestamp(e["ts"]) > iso_timestamp(prev["ts"]):
                uv_by_uid[e["uid"]] = e
            else:
                if not prev.get("name") and e["name"]:
                    prev["name"] = e["name"]
                if not prev.get("login") and e["login"]:
                    prev["login"] = e["login"]

        visitors: List[Dict[str, Any]] = []
        for uid in dict.fromkeys(list(pv_by_uid.keys()) + list(uv_by_uid.keys())):
            pv = pv_by_uid.get(uid)
            uv = uv_by_uid.get(uid)
            last: Optional[str] = None
            last_src: Optional[str] = None
            if pv and (not uv or iso_timestamp(pv["last_read_at"]) >= iso_timestamp(uv["ts"])):
                last, last_src = pv["last_read_at"], "pv_list"
            elif uv:
                last, last_src = uv.get("ts"), "uv_list"
            elif pv:
                last, last_src = pv["last_read_at"], "pv_list"
            visitors.append({
                "user_id": uid,
                "name": first_val((pv or {}).get("name"), (uv or {}).get("name")),
                "login": first_val((pv or {}).get("login"), (uv or {}).get("login")),
                "visit_count": pv["visit_count"] if pv else 0,
                "first_read_at": pv["first_read_at"] if pv else None,
                "last_read_at": last,
                "last_read_source": last_src,
                "in_pv_list": bool(pv),
                "in_uv_list": bool(uv),
            })
        visitors.sort(key=lambda v: (iso_timestamp(v["last_read_at"]), v["user_id"]), reverse=True)

        summary: Dict[str, Any] = {
            "pv": pv_total,
            "uv": uv_total,
            "visit_records": len(visits),
            "visitor_count": len(visitors),
            "visitors_in_pv": len(pv_by_uid),
            "visitors_only_in_uv": sum(1 for v in visitors if not v["in_pv_list"]),
            "pv_records_truncated": bool(pv_total is not None and len(visits) < pv_total),
            "first_read_at": visits[-1]["read_at"] if visits else None,
            "last_read_at": visits[0]["read_at"] if visits else None,
        }
        result["visits"] = visits
        result["visitors"] = visitors
        result["summary"] = summary

        # 写入用户阅读统计（供 finalize_users 合并进用户档案），并统一登记“读者”角色
        for v in visitors:
            uid = v["user_id"]
            self._reader_stats[uid] = {
                "visit_count": v["visit_count"],
                "first_read_at": v["first_read_at"],
                "last_read_at": v["last_read_at"],
                "last_read_source": v["last_read_source"],
            }
            if v["in_pv_list"]:
                detail = f"阅读记录 {v['visit_count']} 次（最近 {summary['visit_records']} 条可见记录内）；最近阅读 {fmt_time(v['last_read_at'])}（北京时间）"
                src = "readers.pv_list"
            else:
                detail = f"最近访问 {fmt_time(v['last_read_at'])}（北京时间，来自 uv_list 最近访客）"
                src = "readers.uv_list"
            self.add_involvement(uid, "读者", detail, src)
        visitor_ids = {v["user_id"] for v in visitors}
        for uid in context_user_ids:
            with self._lock:
                if uid not in visitor_ids and uid in self.users:
                    self.add_involvement(uid, "读者", "出现在 context_users 列表（接口未提供阅读时间）", "readers.context_users")
        return result

    # ---- 可选：团队统计 / 团队成员 ----
    def _collect_group_extras(self) -> Tuple[Optional[Dict[str, Any]], Optional[Dict[str, Any]]]:
        stats_out: Optional[Dict[str, Any]] = None
        members_out: Optional[Dict[str, Any]] = None
        if self.group_stats:
            suffixes = ("statistics", "statistics/members", "statistics/books", "statistics/docs")
            stats_responses = self._run_parallel([
                (
                    self.fetch,
                    (f"官方 v2 · 团队统计 {suffix}", f"/api/v2/groups/{q(self.api_group)}/{suffix}"),
                    {"note": "官方 v2 接口；需要 statistic:read 权限"},
                )
                for suffix in suffixes
            ])
            stats_out = {}
            for suffix, j in zip(suffixes, stats_responses):
                stats_out[suffix] = {"ok": j is not None, "data": unwrap(j) if j is not None else None}
        if self.group_members:
            members: List[Any] = []
            ok_any = False
            for page in range(1, self.max_pages + 1):
                offset = (page - 1) * 100
                params = {"offset": offset} if offset else None
                label = "官方 v2 · 团队成员列表" if page == 1 else f"官方 v2 · 团队成员列表（第 {page} 页）"
                j = self.fetch(
                    label, f"/api/v2/groups/{q(self.api_group)}/users", params,
                    note="官方 v2 接口；需要 group:read 权限",
                )
                if j is None:
                    break
                ok_any = True
                batch = as_list(j)
                if not batch:
                    break
                members.extend(batch)
                if len(batch) < 100:
                    break
            if ok_any:
                role_names = {0: "管理员", 1: "成员", 2: "只读成员"}
                compact: List[Dict[str, Any]] = []
                for m in members:
                    if not isinstance(m, dict):
                        continue
                    u = m.get("user") if isinstance(m.get("user"), dict) else None
                    uid = (u or {}).get("id") or m.get("user_id")
                    role_text = role_names.get(m.get("role"), str(m.get("role")))
                    if isinstance(uid, int):
                        self._member_roles[uid] = role_text
                        if u:
                            self.register_user(u, "v2.group.member.user")
                        compact.append({"user_id": uid, "login": (u or {}).get("login"), "name": (u or {}).get("name"), "role": role_text})
                members_out = {"ok": True, "count": len(compact), "items": compact}
        return stats_out, members_out

    @staticmethod
    def _extract_body_mentions(html_text: str) -> List[int]:
        ids: List[int] = []
        if not html_text:
            return ids
        for m in re.finditer(r"data-(?:user-id|userid|uid)\s*=\s*[\"']?(\d+)", html_text):
            try:
                v = int(m.group(1))
            except ValueError:
                continue
            if v not in ids:
                ids.append(v)
        return ids

    # ---- 目录位置 ----
    def _build_toc(self, toc_resp: Any, toc_items: List[Any], doc_id: int, doc_slug: str) -> Dict[str, Any]:
        info: Dict[str, Any] = {"ok": toc_resp is not None, "total": len(toc_items), "items": toc_items, "position": None}
        if not toc_items:
            return info
        idx: Optional[int] = None
        for i, x in enumerate(toc_items):
            if not isinstance(x, dict):
                continue
            if x.get("doc_id") == doc_id or x.get("id") == doc_id or x.get("slug") == doc_slug:
                idx = i
                break
        if idx is None:
            return info
        cur = toc_items[idx]
        by_uuid = {x.get("uuid"): x for x in toc_items if isinstance(x, dict) and x.get("uuid")}
        chain: List[Dict[str, Any]] = []
        p = cur.get("parent_uuid")
        guard = 0
        while p and p in by_uuid and guard < 30:
            parent = by_uuid[p]
            chain.append({"title": parent.get("title"), "slug": parent.get("slug")})
            p = parent.get("parent_uuid")
            guard += 1
        parent_uuid = cur.get("parent_uuid") or ""
        siblings = [
            {"title": x.get("title"), "slug": x.get("slug"), "uuid": x.get("uuid"), "is_current": i == idx}
            for i, x in enumerate(toc_items)
            if isinstance(x, dict) and (x.get("parent_uuid") or "") == parent_uuid
        ]
        info["position"] = {
            "index": idx + 1, "uuid": cur.get("uuid"), "title": cur.get("title"), "slug": cur.get("slug"),
            "parent_chain": list(reversed(chain)), "siblings": siblings,
        }
        return info

    # ---- 主流程 ----
    def run(self) -> Dict[str, Any]:
        ref = self.ref
        started = time.time()

        # 1) 公开页面（无需 Token，可取组织/团队/知识库元数据，并在无 Token 时兜底）
        self.emit("读取公开页面元数据…")
        candidates = [ref.canonical_url] + ([ref.www_url] if ref.www_url != ref.canonical_url else [])
        page = self._fetch_page(candidates)
        app: Dict[str, Any] = (page or {}).get("appdata") or {}
        app_doc = app.get("doc") if isinstance(app.get("doc"), dict) else {}
        app_book = app.get("book") if isinstance(app.get("book"), dict) else {}
        app_group = app.get("group") if isinstance(app.get("group"), dict) else {}
        app_org = app.get("organization") if isinstance(app.get("organization"), dict) else {}

        # 组织空间站点（用于 Cookie 模式下读取组织内部门 departments）；仅接受 https://*.yuque.com
        org_host_candidate = first_val(app_org.get("host"))
        if not org_host_candidate and app_org.get("login"):
            org_host_candidate = f"https://{app_org.get('login')}.yuque.com"
        org_host_norm = is_yuque_subdomain_host(org_host_candidate or "")
        if not org_host_norm and ref.host and not ref.host.startswith("www."):
            org_host_norm = is_yuque_subdomain_host(f"{ref.scheme}://{ref.host}")
        self.org_host = org_host_norm

        app_group_login = first_val(app_group.get("login"))
        if app_group_login:
            self.api_group = str(app_group_login)
        if app_book.get("slug"):
            self.api_book = str(app_book.get("slug"))
        if app_doc.get("slug"):
            self.api_doc = str(app_doc.get("slug"))

        # 2) 官方 v2：知识库 + 文档详情（并发 GET）
        self.emit("调用官方 v2 接口获取文档详情与正文（并发 GET）…")
        repo_resp, doc_resp = self._run_parallel([
            (
                self.fetch,
                ("官方 v2 · 知识库信息", f"/api/v2/repos/{q(self.api_group)}/{q(self.api_book)}"),
                {"note": "官方 v2 接口；需要 Token"},
            ),
            (
                self.fetch,
                (
                    "官方 v2 · 文档详情与正文",
                    f"/api/v2/repos/{q(self.api_group)}/{q(self.api_book)}/docs/{q(self.api_doc)}",
                ),
                {"note": "官方 v2 接口；需要 Token（返回 Markdown 正文、阅读量 read_count 等）"},
            ),
        ])
        repo = unwrap(repo_resp) if isinstance(unwrap(repo_resp), dict) else {}
        v2doc = unwrap(doc_resp) if isinstance(unwrap(doc_resp), dict) else {}
        if not v2doc and not app_doc:
            raise YuqueError("无法获取文档信息：官方 v2 接口失败（可能未配置 Token、Token 无效或链接有误），且公开页面未解析到 window.appData。请检查链接与 Token 后重试。")

        doc_id = first_not_none(v2doc.get("id"), app_doc.get("id"))
        if not isinstance(doc_id, int):
            raise YuqueError("未能确定文档数字 ID（官方 v2 与公开页面均未提供）。")
        book_id = first_not_none(v2doc.get("book_id"), app_doc.get("book_id"), app_book.get("id"))
        self.doc_id = doc_id
        self.book_id = book_id if isinstance(book_id, int) else None

        # 3-10) 后续接口只依赖 doc_id / book_id，彼此独立，统一并发抓取（按任务顺序合并结果）
        def fetch_web_doc() -> Any:
            return self.fetch(
                "Web · 文档详情（含 Lake 内容与作者对象）", f"/api/docs/{doc_id}",
                params={"book_id": self.book_id}, note="公开只读 Web 接口（未公开文档，仅作补充）",
            )

        def fetch_toc_section() -> Dict[str, Any]:
            toc_resp = self.fetch(
                "官方 v2 · 知识库目录", f"/api/v2/repos/{q(self.api_group)}/{q(self.api_book)}/toc",
                note="官方 v2 接口；需要 Token",
            )
            toc_items = as_list(toc_resp) if toc_resp is not None else []
            return self._build_toc(toc_resp, toc_items, doc_id, self.api_doc)

        def fetch_contributors() -> List[Dict[str, Any]]:
            contrib_resp = self.fetch(
                "Web · 贡献者列表", f"/api/docs/{doc_id}/contributors",
                params={"book_id": self.book_id}, note="Web 只读接口（未公开）",
            )
            contrib_raw = as_list(contrib_resp) if contrib_resp is not None else []
            compact: List[Dict[str, Any]] = []
            for cu in contrib_raw:
                if isinstance(cu, dict):
                    self.register_user(cu, "web.contributors", "贡献者")
                    compact.append({
                        k: cu.get(k) for k in (
                            "id", "login", "name", "role", "isPaid", "member_level",
                            "description", "followers_count", "following_count", "status",
                        ) if k in cu
                    })
            return compact

        self.emit("并发抓取文档详情、目录、贡献者、历史版本、评论、互动与读者明细…")
        (
            web_resp, toc_section, contributors, versions,
            comments_section, actions_section, readers_section, group_data,
        ) = self._run_parallel([
            (fetch_web_doc, (), {}),
            (fetch_toc_section, (), {}),
            (fetch_contributors, (), {}),
            (self._collect_versions, (doc_id,), {}),
            (self._collect_comments, (doc_id, self.book_id), {}),
            (self._collect_actions, (doc_id,), {}),
            (self._collect_readers, (doc_id, self.book_id), {}),
            (self._collect_group_extras, (), {}),
        ])
        web_doc = unwrap(web_resp) if isinstance(unwrap(web_resp), dict) else {}
        group_stats_data, group_members_data = group_data

        # 6) 文档相关人员角色
        v2book = v2doc.get("book") if isinstance(v2doc.get("book"), dict) else {}
        v2repo_group = repo.get("user") if isinstance(repo.get("user"), dict) else {}
        group_from_doc = v2book.get("user") if isinstance(v2book.get("user"), dict) else {}
        creator_id = first_not_none(v2book.get("creator_id"), repo.get("creator_id"), app_book.get("creator_id"))
        book_name = first_val(repo.get("name"), v2book.get("name"), app_book.get("name"), self.api_book)
        group_name = first_val(app_group.get("name"), v2repo_group.get("name"), group_from_doc.get("name"), self.api_group)
        group_id = first_not_none(app_group.get("id"), v2repo_group.get("id"), group_from_doc.get("id"))
        group_owner_id = first_not_none(app_group.get("owner_id"), v2repo_group.get("owner_id"))

        self.register_user(web_doc.get("user"), "web.doc.user", "文档作者/创建者")
        self.register_user(web_doc.get("masterUser"), "web.doc.masterUser", "文档作者/创建者")
        self.register_user(v2doc.get("user"), "v2.doc.user", "文档作者/创建者")
        self.register_user(v2doc.get("creator"), "v2.doc.creator", "文档作者/创建者")
        author_id = first_not_none(v2doc.get("user_id"), web_doc.get("user_id"), get_in(web_doc, "user", "id"), app_doc.get("user_id"))
        if isinstance(author_id, int):
            self.register_unknown_user(author_id, "文档作者/创建者")
        self.register_user(web_doc.get("last_editor"), "web.doc.last_editor", "最后编辑者")
        le_id = first_not_none(v2doc.get("last_editor_id"), get_in(web_doc, "last_editor", "id"), web_doc.get("last_editor_id"))
        if isinstance(le_id, int):
            self.register_unknown_user(le_id, "最后编辑者")
        if isinstance(creator_id, int):
            self.register_unknown_user(creator_id, "知识库创建者", f"知识库「{book_name}」的 creator_id")
        if isinstance(group_owner_id, int):
            self.register_unknown_user(group_owner_id, "团队所有者", f"团队「{group_name}」的 owner_id")

        # 7) 历史版本已在并发阶段完成（versions）

        # 8) 正文与资源提取
        body_markdown = first_val(v2doc.get("body"))
        body_html = first_val(v2doc.get("body_html"))
        body_lake = first_val(v2doc.get("body_lake"))
        web_content = first_val(web_doc.get("content"))
        if not body_markdown and versions.get("details"):
            d0 = versions["details"][0]
            body_markdown = first_val(d0.get("body_md")) or body_markdown
            body_html = body_html or first_val(d0.get("body_html"))
        html_for_extract = body_html or web_content or ""
        ex = extract_content(html_for_extract)
        md_assets = extract_markdown_assets(body_markdown)
        links = dedupe_assets(ex["links"] + md_assets["links"])
        images = dedupe_assets(ex["images"] + md_assets["images"])
        plain_text = ex["text"]
        if not plain_text and body_markdown:
            plain_text = str(body_markdown).strip()
        mentioned_ids = self._extract_body_mentions(html_for_extract)
        for mid in mentioned_ids:
            self.register_unknown_user(mid, "正文中被提及", "正文 HTML 中的用户 ID 标记（data-user-id）")

        # 9) 评论、点赞 / watch / follow、读者明细已在并发阶段完成
        # 10) 可选的团队统计 / 团队成员已在并发阶段完成；补充团队成员角色
        if self._member_roles:
            for uid, role_text in self._member_roles.items():
                if uid in self.users and self.users[uid].get("involvements"):
                    self.add_involvement(uid, "团队成员", f"团队角色：{role_text}", "v2.group.users")

        # 11) 用户资料补全 + 合并
        self.enrich_all_users()
        self.emit("合并用户信息并生成报告…")
        users = self.finalize_users()

        # 12) 组装文章、书籍、团队、组织信息
        desc_article = first_val(v2doc.get("description"), web_doc.get("description"), app_doc.get("description"))
        if desc_article is None:
            desc_article = ""
        article: Dict[str, Any] = {
            "id": doc_id,
            "slug": first_val(v2doc.get("slug"), web_doc.get("slug"), app_doc.get("slug"), self.api_doc),
            "title": first_val(v2doc.get("title"), web_doc.get("title"), app_doc.get("title"), self.api_doc),
            "type": "Doc",
            "description": desc_article,
            "custom_description": first_val(web_doc.get("custom_description"), app_doc.get("custom_description")),
            "cover": first_val(v2doc.get("cover"), web_doc.get("cover"), app_doc.get("cover")),
            "author_id": author_id,
            "last_editor_id": le_id,
            "format": first_val(v2doc.get("format"), web_doc.get("format"), app_doc.get("format")),
            "word_count": first_not_none(v2doc.get("word_count"), web_doc.get("word_count"), app_doc.get("word_count")),
            "read_count": first_not_none(v2doc.get("read_count"), v2doc.get("hits")),
            "likes_count": first_not_none(v2doc.get("likes_count"), web_doc.get("likes_count"), app_doc.get("likes_count")),
            "comments_count": first_not_none(v2doc.get("comments_count"), web_doc.get("comments_count"), app_doc.get("comments_count")),
            "public": first_not_none(v2doc.get("public"), web_doc.get("public"), app_doc.get("public")),
            "status": first_not_none(v2doc.get("status"), web_doc.get("status"), app_doc.get("status")),
            "tags": v2doc.get("tags") if isinstance(v2doc.get("tags"), list) else [],
            "created_at": first_not_none(v2doc.get("created_at"), web_doc.get("created_at"), app_doc.get("created_at")),
            "updated_at": first_not_none(v2doc.get("updated_at"), web_doc.get("updated_at"), app_doc.get("updated_at")),
            "content_updated_at": first_not_none(v2doc.get("content_updated_at"), web_doc.get("content_updated_at"), app_doc.get("content_updated_at")),
            "published_at": first_not_none(v2doc.get("published_at"), web_doc.get("published_at"), app_doc.get("published_at")),
            "first_published_at": first_not_none(v2doc.get("first_published_at"), web_doc.get("first_published_at"), app_doc.get("first_published_at")),
            "latest_version_id": v2doc.get("latest_version_id"),
            "draft_version": first_not_none(web_doc.get("draft_version"), app_doc.get("draft_version")),
            "region": first_val(web_doc.get("region"), app_doc.get("region")),
            "editor_meta": first_val(web_doc.get("editor_meta"), app_doc.get("editor_meta")),
            "abilities": first_val(web_doc.get("abilities"), app_doc.get("abilities")),
            "body_markdown": body_markdown,
            "body_html": body_html,
            "body_lake": body_lake,
            "web_content_lake": web_content,
            "plain_text": plain_text,
            "excerpt": (plain_text[:300].replace("\n", " ") + ("…" if len(plain_text) > 300 else "")) if plain_text else (desc_article[:300] if desc_article else ""),
            "links": links,
            "images": images,
            "mentioned_user_ids": mentioned_ids,
            "urls": {"input": ref.original_url, "canonical": ref.canonical_url, "www": ref.www_url},
            "sources": {"v2_doc": bool(v2doc), "web_doc": bool(web_doc), "appdata_doc": bool(app_doc)},
        }

        book_desc = first_val(repo.get("description"), v2book.get("description"), app_book.get("description"))
        book_info: Dict[str, Any] = {
            "id": self.book_id, "slug": self.api_book, "name": book_name,
            "description": book_desc if book_desc is not None else "",
            "public": first_not_none(repo.get("public"), v2book.get("public"), app_book.get("public")),
            "items_count": first_not_none(repo.get("items_count"), v2book.get("items_count"), app_book.get("items_count")),
            "likes_count": first_not_none(repo.get("likes_count"), app_book.get("likes_count")),
            "watches_count": first_not_none(repo.get("watches_count"), app_book.get("watches_count")),
            "creator_id": creator_id,
            "created_at": first_not_none(repo.get("created_at"), app_book.get("created_at")),
            "updated_at": first_not_none(repo.get("updated_at"), app_book.get("updated_at")),
            "content_updated_at": first_not_none(repo.get("content_updated_at"), app_book.get("content_updated_at")),
            "organization_id": first_not_none(app_book.get("organization_id"), repo.get("organization_id")),
            "cover": first_val(app_book.get("cover"), repo.get("cover")),
            "url": f"https://www.yuque.com/{self.api_group}/{self.api_book}",
            "enable_comment": app_book.get("enable_comment"),
            "enable_like": app_book.get("enable_like"),
            "enable_export": app_book.get("enable_export"),
            "collaboration_count": app_book.get("collaboration_count"),
            "pinned_doc_ids": app_book.get("pinned_doc_ids"),
        }
        grp_desc = first_val(app_group.get("description"), v2repo_group.get("description"))
        group_info: Dict[str, Any] = {
            "id": group_id, "login": self.api_group, "name": group_name,
            "description": grp_desc if grp_desc is not None else "",
            "owner_id": group_owner_id,
            "books_count": first_not_none(app_group.get("books_count"), v2repo_group.get("books_count")),
            "public_books_count": first_not_none(app_group.get("public_books_count"), v2repo_group.get("public_books_count")),
            "members_count": app_group.get("members_count"),
            "public": first_not_none(app_group.get("public"), v2repo_group.get("public")),
            "organization_id": first_not_none(app_group.get("organization_id"), v2repo_group.get("organization_id")),
            "created_at": first_not_none(app_group.get("created_at"), v2repo_group.get("created_at")),
            "updated_at": first_not_none(app_group.get("updated_at"), v2repo_group.get("updated_at")),
            "avatar_url": first_val(app_group.get("avatar_url"), v2repo_group.get("avatar_url")),
            "url": f"https://www.yuque.com/{self.api_group}",
        }
        org_info: Dict[str, Any] = {
            "id": app_org.get("id"), "name": app_org.get("name"), "login": app_org.get("login"),
            "host": app_org.get("host"), "logo": app_org.get("logo"),
        }

        likes = actions_section.get("like", {"ok": False, "count": 0, "items": []})
        watch = actions_section.get("watch", {"ok": False, "count": 0, "items": []})
        follow = actions_section.get("follow", {"ok": False, "count": 0, "items": []})
        interactions: Dict[str, Any] = {
            "read_count": article["read_count"],
            "read_count_note": None if article["read_count"] is not None else "未获取（需配置 Token 调用官方 v2 文档详情）",
            "likes": {"ok": bool(likes.get("ok")), "reported_count": article["likes_count"], "fetched_count": likes.get("count", 0), "items": likes.get("items", [])},
            "watch": {"ok": bool(watch.get("ok")), "fetched_count": watch.get("count", 0), "items": watch.get("items", [])},
            "follow": {"ok": bool(follow.get("ok")), "fetched_count": follow.get("count", 0), "items": follow.get("items", [])},
            "comments": {
                "ok": bool(comments_section.get("ok")), "reported_count": article["comments_count"],
                "fetched_count": comments_section.get("count", 0), "items": comments_section.get("items", []),
            },
            "readers": readers_section,
        }

        request_log = self.client.request_log
        report: Dict[str, Any] = {
            "meta": {
                "tool": TOOL_NAME, "tool_version": TOOL_VERSION,
                "generated_at": now_utc(),
                "generated_at_beijing": datetime.now(BEIJING_TZ).strftime("%Y-%m-%d %H:%M:%S"),
                "read_only": True,
                "token_configured": bool(self.client.token),
                "cookie_configured": bool(self.client.cookie),
                "api_base": self.client.base_url,
                "timezone_note": "JSON 中时间为 API 原始 UTC 字符串；页面与 Markdown 报告展示为北京时间（UTC+8）。",
                "request_count": len(request_log),
                "duration_seconds": round(time.time() - started, 2),
            },
            "input": {"url": ref.original_url, "host": ref.host, "group": self.api_group, "book": self.api_book, "doc": self.api_doc},
            "article": article,
            "book": book_info,
            "group": group_info,
            "organization": org_info,
            "toc": toc_section,
            "contributors": {"count": len(contributors), "items": contributors},
            "versions": versions,
            "interactions": interactions,
            "group_statistics": group_stats_data,
            "group_members": group_members_data,
            "users": users,
            "capabilities": self.capabilities,
            "request_log": request_log,
        }
        return report


# ---------------------------------------------------------------------------
# Markdown 报告渲染
# ---------------------------------------------------------------------------

def dept_display_list(u: Dict[str, Any]) -> List[str]:
    """用户的可读部门列表（支持多部门）；兼容只有旧字段 department 的报告。"""
    vals: List[str] = []
    disp = u.get("departments_display")
    if isinstance(disp, list):
        vals = [x.strip() for x in disp if isinstance(x, str) and x.strip()]
    if not vals:
        raw = u.get("departments")
        if isinstance(raw, list):
            for x in raw:
                if isinstance(x, str) and x.strip():
                    pretty = fmt_department(x)
                    if pretty and pretty not in vals:
                        vals.append(pretty)
    if not vals and u.get("department"):
        pretty = fmt_department(u.get("department"))
        if pretty:
            vals = [pretty]
    return vals


def _dept_md(u: Dict[str, Any], short: bool = False) -> str:
    st = u.get("department_status")
    if st == "known":
        vals = dept_display_list(u)
        if vals:
            return "；".join(vals)
        return str(u.get("department") or "-")
    if short:
        return "未填写" if st == "not_filled" else "未知"
    if st == "not_filled":
        return f"未填写（{u.get('department_note') or '接口返回空值'}）"
    return f"未知（{u.get('department_note') or '未能获取'}）"


def _cap_request(cap: Dict[str, Any]) -> str:
    path = str(cap.get("path") or "")
    query = cap.get("query") or {}
    clean = [(k, v) for k, v in query.items() if v is not None and v != ""]
    if clean:
        qs = urllib.parse.urlencode(clean, doseq=True)
        if qs:
            path = f"{path}?{qs}"
    if len(path) > 110:
        path = path[:107] + "…"
    return f"`GET {path}`"


def _cap_note(cap: Dict[str, Any]) -> str:
    parts: List[str] = []
    if not cap.get("ok") and cap.get("message"):
        parts.append(str(cap.get("message")))
    if cap.get("hint"):
        parts.append(str(cap.get("hint")))
    if cap.get("note"):
        parts.append(str(cap.get("note")))
    if cap.get("ok") and cap.get("count") is not None:
        parts.append(f"返回 {cap.get('count')} 项")
    return " ".join(parts) if parts else "-"


def render_markdown(rep: Dict[str, Any], article_filename: Optional[str] = None) -> str:
    meta = rep.get("meta") or {}
    art = rep.get("article") or {}
    book = rep.get("book") or {}
    grp = rep.get("group") or {}
    org = rep.get("organization") or {}
    versions = rep.get("versions") or {}
    inter = rep.get("interactions") or {}
    toc = rep.get("toc") or {}
    users: List[Dict[str, Any]] = rep.get("users") or []
    users_by_id = {u.get("id"): u for u in users}

    def user_ref(uid: Any) -> str:
        u = users_by_id.get(uid)
        if not u:
            return f"未知用户（ID {uid}）" if uid is not None else "-"
        s = str(u.get("display_name") or f"ID {uid}")
        if u.get("login"):
            s += f"（@{u['login']}）"
        s += f" · ID {uid}"
        return s

    L: List[str] = []
    A = L.append
    A(f"# 语雀文章只读分析报告：{art.get('title') or '(无标题)'}")
    A("")
    A(f"> 生成时间：{fmt_time(meta.get('generated_at'))}（北京时间）  ")
    A(f"> 工具：{meta.get('tool')} v{meta.get('tool_version')} · 只读 GET 请求 {meta.get('request_count')} 次 · 耗时 {meta.get('duration_seconds')} 秒  ")
    A(f"> 凭据：Token {'已配置' if meta.get('token_configured') else '未配置'} · Cookie {'已配置' if meta.get('cookie_configured') else '未配置'}（均不写入报告）")
    A("")
    A("## 1. 文章概览")
    A("")
    A("| 字段 | 内容 |")
    A("| --- | --- |")
    A(f"| 标题 | {md_cell(art.get('title'))} |")
    A(f"| 文档 ID / Slug | {md_cell(art.get('id'))} / `{md_cell(art.get('slug'))}` |")
    A(f"| 原文链接 | {art.get('urls', {}).get('canonical') or '-'} |")
    A(f"| 作者 | {md_cell(user_ref(art.get('author_id')))} |")
    A(f"| 最后编辑者 | {md_cell(user_ref(art.get('last_editor_id')))} |")
    A(f"| 知识库 | {md_cell(book.get('name'))}（`{md_cell(book.get('slug'))}`，ID {md_cell(book.get('id'))}，共 {md_cell(book.get('items_count'))} 篇） |")
    A(f"| 团队 | {md_cell(grp.get('name'))}（`{md_cell(grp.get('login'))}`，ID {md_cell(grp.get('id'))}，成员 {md_cell(grp.get('members_count'))}） |")
    org_text = "-"
    if org.get("name") or org.get("id"):
        org_text = f"{org.get('name') or '-'}（`{org.get('login') or '-'}`，ID {org.get('id') if org.get('id') is not None else '-'}）"
    A(f"| 组织 | {md_cell(org_text)} |")
    A(f"| 创建 / 首次发布 | {fmt_time(art.get('created_at'))} / {fmt_time(art.get('first_published_at'))} |")
    A(f"| 最近更新 | {fmt_time(art.get('content_updated_at') or art.get('updated_at'))} |")
    A(f"| 字数 | {md_cell(art.get('word_count'))} |")
    A(f"| 阅读量 | {md_cell(art.get('read_count')) if art.get('read_count') is not None else '未获取（需 Token）'} |")
    A(f"| 点赞 / 评论 | {md_cell(art.get('likes_count'))} / {md_cell(art.get('comments_count'))} |")
    A(f"| 历史版本 | {versions.get('count') if versions.get('ok') else '未获取'} |")
    pub = art.get("public")
    A(f"| 公开状态 | {'公开' if pub == 1 else ('私密/未公开' if pub == 0 else md_cell(pub))} |")
    tags = art.get("tags") or []
    A(f"| 标签 | {md_cell('、'.join(str(t) for t in tags) if tags else '无')} |")
    if art.get("description"):
        A(f"| 简介 | {md_cell(art.get('description'))} |")
    A("")

    A("## 2. 正文")
    A("")
    if art.get("body_markdown"):
        A(str(art.get("body_markdown")).strip())
        A("")
        if article_filename:
            A(f"> 纯 Markdown 正文已另存为 `{article_filename}`；HTML/Lake 原文见 JSON 报告。")
    elif art.get("plain_text"):
        A("> 未获取 Markdown 正文（需要 Token 调用官方 v2 接口），以下为从 HTML 提取的正文文本：")
        A("")
        A(str(art.get("plain_text")).strip())
    else:
        A("> 未能获取正文。")
    A("")

    A("## 3. 互动数据与接口能力")
    A("")
    likes = inter.get("likes") or {}
    comments = inter.get("comments") or {}
    readers = inter.get("readers") or {}
    watch = inter.get("watch") or {}
    follow = inter.get("follow") or {}
    A(f"- 阅读量：{inter.get('read_count') if inter.get('read_count') is not None else '未获取（需 Token）'}")
    like_state = "成功" if likes.get("ok") else ("失败" if likes.get("ok") is False else "未获取")
    A(f"- 点赞：文档计数 {art.get('likes_count') if art.get('likes_count') is not None else '-'}，点赞用户列表{like_state}（{likes.get('fetched_count', 0)} 位）")
    cm_state = "成功" if comments.get("ok") else "失败"
    A(f"- 评论：文档计数 {art.get('comments_count') if art.get('comments_count') is not None else '-'}，评论列表{cm_state}（{comments.get('fetched_count', 0)} 条）")
    if watch.get("ok") or follow.get("ok"):
        A(f"- Watch / Follow 用户：{watch.get('fetched_count', 0)} / {follow.get('fetched_count', 0)}")
    r_sum = readers.get("summary") or {}
    rd_parts = []
    for name, ent in (readers.get("endpoints") or {}).items():
        if ent.get("ok"):
            if name == "pv_list" and r_sum.get("visit_records"):
                part = f"pv_list 成功（最近 {r_sum['visit_records']} 条记录"
                if r_sum.get("pv") is not None:
                    part += f" / 总阅读 {r_sum['pv']}"
                rd_parts.append(part + "）")
            elif name == "uv_list" and r_sum.get("visitor_count"):
                part = f"uv_list 成功（{r_sum['visitor_count']} 位读者"
                if r_sum.get("uv") is not None:
                    part += f" / 总访客 {r_sum['uv']}"
                rd_parts.append(part + "）")
            else:
                rd_parts.append(f"{name} 成功")
        elif ent.get("status"):
            rd_parts.append(f"{name} 失败（HTTP {ent.get('status')}）")
        else:
            rd_parts.append(f"{name} 未尝试")
    A(f"- 读者明细（pv_list / uv_list / context_users）：{'；'.join(rd_parts) if rd_parts else '未尝试'}")
    if r_sum.get("visitor_count") and r_sum.get("last_read_at"):
        A(f"- 读者阅读时间：{r_sum.get('visitor_count')} 位读者；可见阅读记录 {r_sum.get('visit_records', 0)} 条，"
          f"时间范围 {fmt_time(r_sum.get('first_read_at'))} 至 {fmt_time(r_sum.get('last_read_at'))}（北京时间，完整时间线见第 9 节）")
    A("")
    A("| 数据项 / 接口能力 | 请求 | 状态 | 说明 |")
    A("| --- | --- | --- | --- |")
    for cap in rep.get("capabilities") or []:
        if cap.get("ok"):
            st = "成功"
        elif cap.get("http_status") is None and cap.get("message") == "未尝试":
            st = "未尝试"
        elif cap.get("http_status"):
            st = f"失败（HTTP {cap.get('http_status')}）"
        else:
            st = f"失败（{cap.get('message') or '未执行'}）"
        req = _cap_request(cap).replace("|", "\\|")
        A(f"| {md_cell(cap.get('label'))} | {req} | {md_cell(st)} | {md_cell(_cap_note(cap))} |")
    A("")

    A(f"## 4. 涉及用户总览（{len(users)} 位）")
    A("")
    known = sum(1 for u in users if u.get("department_status") == "known")
    not_filled = sum(1 for u in users if u.get("department_status") == "not_filled")
    unknown = sum(1 for u in users if u.get("department_status") == "unknown")
    A(f"按用户 ID 去重，共 {len(users)} 位。部门信息：{known} 位已知，{not_filled} 位未填写，{unknown} 位未知。")
    dept_dist: Dict[str, int] = {}
    for u in users:
        for dname in dept_display_list(u):
            dept_dist[dname] = dept_dist.get(dname, 0) + 1
    if dept_dist:
        ordered_d = sorted(dept_dist.items(), key=lambda kv: (-kv[1], kv[0]))
        shown_d = ordered_d[:15]
        more_d = len(ordered_d) - len(shown_d)
        A("")
        A("部门分布（同一人可属于多个部门）：" + "；".join(f"{md_cell(name)}（{n} 位）" for name, n in shown_d)
          + (f"；等共 {len(ordered_d)} 个部门" if more_d > 0 else ""))
    A("")
    A("| # | 姓名 | 登录名 | 用户 ID | 部门 | 所在地 | 参与角色 | 主页 |")
    A("| --- | --- | --- | --- | --- | --- | --- | --- |")
    for i, u in enumerate(users, 1):
        login = f"`{u.get('login')}`" if u.get("login") else "-"
        url = u.get("url") or "-"
        loc = u.get("location") or "-"
        A(f"| {i} | {md_cell(u.get('name') or ('未知' if not u.get('login') else u.get('login')))} | {login} | {u.get('id')} | {md_cell(_dept_md(u, short=True))} | {md_cell(loc)} | {md_cell(u.get('involvement_summary') or '-')} | {md_cell(url)} |")
    A("")

    A("## 5. 用户详细档案")
    A("")
    for i, u in enumerate(users, 1):
        title = u.get("display_name") or f"用户 {u.get('id')}"
        A(f"### 5.{i} {title}" + (f"（@{u['login']}）" if u.get("login") else ""))
        A("")
        A(f"- 用户 ID：`{u.get('id')}`")
        A(f"- 登录名：{('`' + str(u.get('login')) + '`') if u.get('login') else '未知（接口未返回）'}")
        A(f"- 主页：{u.get('url') or '未知'}")
        if u.get("avatar_url"):
            A(f"- 头像：{u.get('avatar_url')}")
        depts_disp = dept_display_list(u) if u.get("department_status") == "known" else []
        if len(depts_disp) > 1:
            A("- 部门：")
            for dname in depts_disp:
                A(f"  - {dname}")
        else:
            A(f"- 部门：{_dept_md(u)}")
        if u.get("org_name"):
            A(f"- 组织内名称：{u.get('org_name')}")
        jt = u.get("job_title")
        A(f"- 职位：{jt if (isinstance(jt, str) and jt.strip()) else ('未填写（接口返回空值）' if jt is not None else '未知')}")
        A(f"- 所在地：{u.get('location') or '未填写 / 未知'}")
        desc = u.get("description")
        A(f"- 简介：{desc.strip() if isinstance(desc, str) and desc.strip() else '未填写'}")
        A(f"- 关注 / 粉丝：{u.get('following_count') if u.get('following_count') is not None else '未知'} / {u.get('followers_count') if u.get('followers_count') is not None else '未知'}")
        A(f"- 账号创建时间：{fmt_time(u.get('account_created_at')) if u.get('account_created_at') else '未知'}")
        paid = u.get("is_paid")
        A(f"- 会员状态：{'付费会员' if paid else ('非付费会员' if paid is False else '未知')}；团队角色：{u.get('team_role') or '非团队成员 / 未知'}")
        if u.get("last_read_at"):
            if u.get("first_read_at"):
                A(f"- 阅读记录：{u.get('visit_count')} 次（pv_list 最近可见记录）；首次阅读 {fmt_time(u.get('first_read_at'))}，最近阅读 {fmt_time(u.get('last_read_at'))}（北京时间）")
            else:
                A(f"- 最近访问：{fmt_time(u.get('last_read_at'))}（北京时间，来自 uv_list；更早的访问记录未包含在 pv_list 返回中）")
        if u.get("organizations"):
            A(f"- 所属组织（原始数据）：`{json.dumps(u.get('organizations'), ensure_ascii=False)}`")
        if u.get("groups"):
            A(f"- 所属团队（原始数据）：`{json.dumps(u.get('groups'), ensure_ascii=False)}`")
        if u.get("enrichment_errors"):
            A(f"- 资料接口异常：{md_cell('；'.join(f'{k}: {v}' for k, v in u['enrichment_errors'].items()))}")
        snap_keys = ", ".join(f"`{k}`" for k in (u.get("sources") or {}).keys())
        A(f"- 数据来源（原始快照）：{snap_keys or '无'}")
        A("- 参与情况：")
        for inv in u.get("involvements") or []:
            detail = f"：{inv.get('detail')}" if inv.get("detail") else ""
            src = f"（来源 `{inv.get('source')}`）" if inv.get("source") else ""
            A(f"  - **{inv.get('role')}**{detail}{src}")
        A("")

    A("## 6. 历史版本")
    A("")
    if versions.get("ok"):
        A(f"共 {versions.get('count')} 个版本（按发布时间倒序；官方接口最多返回最近 100 个）。")
        A("")
        A("| # | 版本 ID | 标题 | 发布者 | 发布时间（北京时间） |")
        A("| --- | --- | --- | --- | --- |")
        for i, v in enumerate(versions.get("items") or [], 1):
            A(f"| {i} | {v.get('id')} | {md_cell(v.get('title'))} | {md_cell(user_ref(v.get('user_id')))} | {fmt_time(v.get('created_at'))} |")
        if versions.get("details"):
            A("")
            A(f"已抓取 {len(versions.get('details'))} 个版本详情（正文等），见 JSON 报告 `versions.details`。")
    else:
        A(f"未获取历史版本：官方 v2 接口调用失败（通常需要有效 Token）。详情见第 3 节接口能力表。")
    A("")

    A(f"## 7. 评论（{comments.get('fetched_count', 0)} 条）")
    A("")
    if comments.get("ok"):
        items = comments.get("items") or []
        if not items:
            A("没有评论。")
        else:
            by_id = {c.get("id"): c for c in items if c.get("id") is not None}
            children: Dict[Any, List[Dict[str, Any]]] = {}
            roots: List[Dict[str, Any]] = []
            for c in sorted(items, key=lambda x: (str(x.get("created_at") or ""), x.get("id") or 0)):
                pid = c.get("parent_id")
                if pid is not None and pid in by_id and pid != c.get("id"):
                    children.setdefault(pid, []).append(c)
                else:
                    roots.append(c)

            def walk_comment(c: Dict[str, Any], depth: int, visited: set) -> None:
                cid = c.get("id")
                if cid in visited:
                    return
                visited.add(cid)
                u = users_by_id.get(c.get("user_id")) or {}
                nm = u.get("display_name") or f"未知用户（ID {c.get('user_id')}）"
                lgn = f" @{u['login']}" if u.get("login") else ""
                head = f"- **{nm}**{lgn} · ID {c.get('user_id')} · {fmt_time(c.get('created_at'))}"
                if c.get("parent_id"):
                    tu = users_by_id.get(c.get("to_user_id")) or {}
                    tname = tu.get("display_name") or (f"ID {c.get('to_user_id')}" if c.get("to_user_id") is not None else "未知")
                    head += f" · 回复 {tname}"
                if c.get("likes_count"):
                    head += f" · 赞 {c['likes_count']}"
                indent = "  " * depth
                A(indent + head)
                text = (c.get("text") or "").strip() or "（无文本内容）"
                for ln in text.splitlines():
                    A(indent + "  " + ln)
                if c.get("links"):
                    A(indent + "  " + "链接：" + " ".join(f"[{md_link_text(l.get('text') or l.get('url'))}]({l.get('url')})" for l in c.get("links") or []))
                A(indent + "  " + f"（评论 ID：{cid}）")
                for ch in children.get(cid, []):
                    walk_comment(ch, depth + 1, visited)

            visited: set = set()
            for r in roots:
                walk_comment(r, 0, visited)
                A("")
            A(f"> 报告展示 {len(items)} 条（文档计数 {art.get('comments_count') if art.get('comments_count') is not None else '-'}）。")
    else:
        A("未获取评论：Web 评论接口调用失败，详情见第 3 节接口能力表。")
    A("")

    A(f"## 8. 点赞用户（{likes.get('fetched_count', 0)} 位）")
    A("")
    if likes.get("ok"):
        litems = likes.get("items") or []
        if not litems:
            A("没有点赞用户数据。")
        else:
            A("| # | 姓名 | 登录名 | 用户 ID | 点赞时间（北京时间） | 部门 |")
            A("| --- | --- | --- | --- | --- | --- |")
            for i, it in enumerate(litems, 1):
                u = users_by_id.get(it.get("id")) or {}
                A(f"| {i} | {md_cell(u.get('name') or it.get('name') or '未知')} | {('`' + str(u.get('login') or it.get('login')) + '`') if (u.get('login') or it.get('login')) else '-'} | {it.get('id')} | {fmt_time(it.get('action_created_at'))} | {md_cell(_dept_md(u, short=True) if u else '未知')} |")
    else:
        A("未获取点赞用户：接口调用失败，详情见第 3 节接口能力表。")
    if watch.get("items"):
        A("")
        A(f"Watch 用户：{len(watch.get('items') or [])} 位")
    if follow.get("items"):
        A("")
        A(f"Follow 用户：{len(follow.get('items') or [])} 位")
    A("")

    A("## 9. 读者明细（pv_list / uv_list / context_users）")
    A("")
    ep_map = readers.get("endpoints") or {}
    r_sum = readers.get("summary") or {}
    r_visits = readers.get("visits") or []
    r_visitors = readers.get("visitors") or []
    if not ep_map:
        A("未尝试。")
    for name, ent in ep_map.items():
        if ent.get("ok"):
            n = ent.get("extracted_users", 0)
            extra = ""
            if name == "pv_list" and r_sum.get("visit_records"):
                extra = f"；解析出 {r_sum['visit_records']} 条阅读记录（按时间倒序见下文）"
            elif name == "uv_list" and r_sum.get("visitor_count"):
                extra = f"；解析出 {r_sum['visitor_count']} 位读者"
            A(f"- **{name}**：成功（原始数据已保存到 JSON 报告 readers.endpoints.{name}.raw；可识别用户 {n} 位{extra}）")
        elif ent.get("status"):
            A(f"- **{name}**：失败（HTTP {ent.get('status')} {ent.get('message') or ''}）— {ent.get('hint') or '无权限或接口不可用'}")
        else:
            A(f"- **{name}**：未尝试 — {ent.get('hint') or ent.get('message') or '-'}")

    def _reader_display(v: Dict[str, Any]) -> str:
        u = users_by_id.get(v.get("user_id"))
        if u and u.get("display_name"):
            return str(u["display_name"])
        if v.get("name"):
            return str(v["name"])
        if v.get("user_id") is not None:
            return f"未知读者（ID {v['user_id']}）"
        return "未知读者（匿名访问）"

    if r_visits:
        A("")
        A(f"### 读者阅读时间线（按时间倒序，最新在前；共 {len(r_visits)} 条）")
        A("")
        if r_sum.get("pv_records_truncated"):
            more = int(r_sum.get("pv") or 0) - len(r_visits)
            A(f"> pv_list 仅返回最近 {len(r_visits)} 条访问记录；文档总阅读量为 {r_sum.get('pv')}，更早的 {more} 次访问未包含在接口响应中。")
        A("> 时间均为北京时间（UTC+8），按阅读时间倒序排列（最新在前）。JSON 报告 `interactions.readers.visits` 中保留同样的顺序与 UTC 原始时间。")
        A("")
        A("| # | 阅读时间（北京时间） | 读者 | 登录名 | 用户 ID | 部门 |")
        A("| --- | --- | --- | --- | --- | --- |")
        for i, v in enumerate(r_visits, 1):
            u = users_by_id.get(v.get("user_id"))
            login = v.get("login") or (u.get("login") if u else None)
            login_md = f"`{login}`" if login else "-"
            dept = _dept_md(u, short=True) if u else "-"
            uid_txt = v.get("user_id") if v.get("user_id") is not None else "-"
            A(f"| {i} | {fmt_time(v.get('read_at'))} | {md_cell(_reader_display(v))} | {login_md} | {uid_txt} | {md_cell(dept)} |")
    if r_visitors:
        A("")
        A(f"### 按读者汇总（{len(r_visitors)} 位，按最近阅读时间倒序）")
        A("")
        A("> “可见阅读记录”仅统计 pv_list 返回的最近访问记录；“仅 uv_list”表示该读者只出现在最近访客名单中（阅读发生在更早时间，接口仅给出最近访问时间）。")
        A("")
        A("| # | 读者 | 登录名 | 用户 ID | 可见阅读记录 | 首次阅读（北京时间） | 最近阅读（北京时间） | 最近来源 | 部门 |")
        A("| --- | --- | --- | --- | --- | --- | --- | --- | --- |")
        for i, v in enumerate(r_visitors, 1):
            u = users_by_id.get(v.get("user_id"))
            login = v.get("login") or (u.get("login") if u else None)
            login_md = f"`{login}`" if login else "-"
            cnt = f"{v.get('visit_count')} 次" if v.get("in_pv_list") else "—（仅 uv_list）"
            first_t = fmt_time(v.get("first_read_at")) if v.get("first_read_at") else "—"
            last_t = fmt_time(v.get("last_read_at")) if v.get("last_read_at") else "—"
            src = "pv_list" if v.get("last_read_source") == "pv_list" else ("uv_list（仅最近访客）" if v.get("last_read_source") else "-")
            dept = _dept_md(u, short=True) if u else "-"
            A(f"| {i} | {md_cell(_reader_display(v))} | {login_md} | {v.get('user_id')} | {cnt} | {first_t} | {last_t} | {src} | {md_cell(dept)} |")

        # 9.3 按读者列出每一次可见访问（最新在前），满足“看某个用户的每一次访问记录”
        visits_by_uid: Dict[Any, List[Dict[str, Any]]] = {}
        for x in r_visits:
            visits_by_uid.setdefault(x.get("user_id"), []).append(x)
        A("")
        A("### 按读者：每次可见访问时间（最新在前）")
        A("")
        if r_sum.get("pv_records_truncated"):
            A(f"> 语雀 pv_list 只返回最近 {len(r_visits)} 条访问记录（文档总阅读 {r_sum.get('pv')} 次），因此下列每位读者只列出这 {len(r_visits)} 条记录中能看到的访问；更早的访问记录 API 未提供。")
            A("")
        for v in r_visitors:
            uid = v.get("user_id")
            u = users_by_id.get(uid)
            login = v.get("login") or (u.get("login") if u else None)
            ident = f"`{login}`" if login else "-"
            uid_txt = uid if uid is not None else "-"
            times = [fmt_time(x.get("read_at")) for x in visits_by_uid.get(uid, [])]
            if times:
                A(f"- **{_reader_display(v)}**（{ident}，ID {uid_txt}）— {len(times)} 次：{'、'.join(times)}")
            else:
                last_t = fmt_time(v.get("last_read_at")) if v.get("last_read_at") else "—"
                A(f"- **{_reader_display(v)}**（{ident}，ID {uid_txt}）— pv_list 可见记录中无访问；仅 uv_list 最近访问：{last_t}")
        if visits_by_uid.get(None):
            times = [fmt_time(x.get("read_at")) for x in visits_by_uid[None]]
            A(f"- **匿名访问（无用户 ID）** — {len(times)} 次：{'、'.join(times)}")
    if readers.get("extracted_users"):
        A("")
        A("### 各端点识别到的用户")
        A("")
        A("| 姓名 | 登录名 | 用户 ID | 来源接口 |")
        A("| --- | --- | --- | --- |")
        for x in readers["extracted_users"]:
            A(f"| {md_cell(x.get('name'))} | {md_cell(x.get('login'))} | {x.get('id')} | {md_cell(x.get('source'))} |")
    A("")

    A("## 10. 知识库目录与文章资源")
    A("")
    if toc.get("ok"):
        pos = toc.get("position")
        A(f"知识库目录共 {toc.get('total', 0)} 项。")
        if pos:
            A(f"- 当前文档位置：第 {pos.get('index')} 项")
            chain = pos.get("parent_chain") or []
            if chain:
                A("- 上级目录：" + " ← ".join(str(x.get("title")) for x in reversed(chain)))
            sibs = pos.get("siblings") or []
            if sibs:
                A("- 同级文档：" + "、".join((f"**{s.get('title')}（当前）**" if s.get("is_current") else str(s.get("title"))) for s in sibs))
        A("")
        A("<details><summary>展开完整目录</summary>")
        A("")
        cur_uuid = pos.get("uuid") if pos else None
        for it in toc.get("items") or []:
            if not isinstance(it, dict):
                continue
            depth = max(0, int(it.get("depth") or 1) - 1)
            marker = " ◀ 当前" if cur_uuid and it.get("uuid") == cur_uuid else ""
            A("  " * depth + f"- {it.get('title') or it.get('slug') or '(无标题)'}{marker}")
        A("")
        A("</details>")
    else:
        A("未获取目录（官方 v2 接口失败，通常需要有效 Token）。")
    A("")
    art_links = art.get("links") or []
    art_images = art.get("images") or []
    A(f"正文链接（{len(art_links)} 个，已去重）：")
    A("")
    if art_links:
        for l in art_links:
            txt = l.get("text") or l.get("url")
            A(f"- [{md_link_text(txt)}]({l.get('url')})")
    else:
        A("- 无")
    A("")
    A(f"正文图片（{len(art_images)} 张，已去重）：")
    A("")
    if art_images:
        for img in art_images:
            A(f"- {img.get('url')}" + (f" （{img.get('alt')}）" if img.get("alt") else ""))
    else:
        A("- 无")
    if art.get("mentioned_user_ids"):
        A("")
        A("正文中标记的用户 ID：" + "、".join(f"`{x}`" for x in art.get("mentioned_user_ids") or []))
    A("")

    A("## 11. 方法与限制")
    A("")
    A("- 只读保证：本工具仅向语雀发送 HTTP GET 请求，不包含任何写入、修改、删除、回滚文章/知识库/版本的调用。")
    A("- 官方 v2 接口（文档正文、阅读量、目录、历史版本）需要 `X-Auth-Token`；不含 Token 时降级使用公开页面与 Web 只读接口。")
    A("- 部门字段优先取自组织空间（如 `https://pkuschool.yuque.com`）的 `/api/users/{id}/profile` → `departments`（完整路径列表，如“北大附中 - 教师 - 高中部”，同一人可属于多个部门）；该接口只在登录会话（Cookie）下返回组织内部门，公开 Token 仅能读到 `department`（通常为 `null`）。未配置或未生效时如实标注“未知”，组织资料确认无部门时标注“未填写”，不会编造。")
    A("- 逐读者明细（pv_list / uv_list / context_users）与组织内部门字段都需要浏览器登录会话 Cookie（页面“高级选项 → Cookie”或环境变量 `YUQUE_COOKIE`）；读者明细还要求账号具备文档管理/更新权限，成功时原始响应保存在 JSON 报告 `interactions.readers.endpoints.*.raw`。")
    A("- 读者阅读时间来自 `pv_list` 的 `recentVisitHistory[].updated_at`（UTC，报告展示为北京时间），接口单次最多返回最近 1000 条访问记录；`uv_list` 的 `recentVisitors` 给出读者最近访问时间（最多 uv 位读者）；`interactions.readers.visits` 按时间倒序、`interactions.readers.visitors` 按最近阅读时间倒序保存。")
    A("- 历史版本接口最多返回最近 100 个已发布版本；团队统计/成员接口需要额外 scope（`statistic:read` / `group:read`）。")
    A("- Web 只读接口未在官方 OpenAPI 中公开，可能随语雀升级变动；失败时会记录 HTTP 状态、错误信息与提示，不影响其余数据。")
    A("- 隐私提示：报告仅包含语雀公开接口返回的信息；Token 与 Cookie 不会写入报告、日志或 Markdown。")
    A("")
    return "\n".join(L).rstrip() + "\n"


# ---------------------------------------------------------------------------
# Web / Serverless 共用的抓取事件流（NDJSON 的每条事件）
# ---------------------------------------------------------------------------

def run_inspect(
    payload: Dict[str, Any],
    emit: Any,
    *,
    enrich_workers: int = DEFAULT_ENRICH_WORKERS,
    workers: int = 4,
    time_budget: Optional[float] = None,
) -> None:
    """执行一次只读抓取并通过 emit 回调发送事件：start / progress / result / error。

    本地 web_server.py 与 Vercel 函数 api/inspect.py 共用本函数。
    Token / Cookie 只进入本次请求的 HttpClient 内存，不写入事件、报告或日志。
    time_budget：可选的总耗时预算（秒）。临近/超过后跳过剩余的逐用户资料补全与
    可选请求，提前生成并返回当前已抓取到的报告，避免 Serverless 函数被平台超时中止。
    """
    deadline: Optional[float] = None
    if time_budget is not None:
        try:
            budget_val = float(time_budget)
        except (TypeError, ValueError):
            budget_val = 0.0
        if budget_val > 0:
            deadline = time.monotonic() + budget_val
    try:
        url = str(payload.get("url") or "").strip()
        token = str(payload.get("token") or "").strip()
        cookie = str(payload.get("cookie") or "").strip()
        ref = parse_article_url(url)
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
        client = HttpClient(
            base_url=API_BASE, token=token or None, cookie=cookie or None,
            referer=ref.canonical_url, origin=f"{ref.scheme}://{ref.host}",
            timeout=25.0, delay=DEFAULT_REQUEST_DELAY, max_retries=3,
            deadline=deadline,
        )
        inspector = Inspector(
            ref, client, max_pages=max_pages,
            enrich_users=bool(payload.get("enrich_users", True)),
            readers_mode=readers,
            version_detail_count=vdc,
            include_extra_actions=bool(payload.get("include_extra_actions", True)),
            group_stats=bool(payload.get("group_stats", False)),
            group_members=bool(payload.get("group_members", False)),
            enrich_workers=max(1, int(enrich_workers)),
            workers=max(1, min(int(workers), 8)),
            deadline=deadline,
            progress=lambda msg: emit({"type": "progress", "message": msg}),
        )
        report = inspector.run()
        inp = report.get("input") or {}
        base = sanitize_filename(f"{inp.get('group')}_{inp.get('book')}_{inp.get('doc')}")
        markdown = render_markdown(report, article_filename=f"{base}.article.md")
        article_md = build_article_markdown(report)
        emit({
            "type": "result", "report": report, "markdown": markdown,
            "article_markdown": article_md, "file_base": base,
        })
    except (YuqueError, ValueError) as e:
        try:
            emit({"type": "error", "message": str(e)})
        except OSError:
            pass
    except HttpError as e:
        try:
            emit({"type": "error", "message": f"HTTP {e.status}: {e.message}"})
        except OSError:
            pass
    except (BrokenPipeError, ConnectionResetError):
        raise
    except Exception as e:  # 服务端堆栈只打印到控制台，不含 Token/Cookie
        traceback.print_exc()
        try:
            emit({"type": "error", "message": f"服务内部错误：{e}"})
        except OSError:
            pass


def build_article_markdown(report: Dict[str, Any]) -> str:
    art = report.get("article") or {}
    meta = report.get("meta") or {}
    title = art.get("title") or "(无标题)"
    url = (art.get("urls") or {}).get("canonical") or ""
    body = first_val(art.get("body_markdown"), art.get("plain_text"), art.get("excerpt"))
    lines = [f"# {title}", "", f"> 原文：{url}", f"> 抓取时间：{meta.get('generated_at_beijing') or fmt_time(meta.get('generated_at'))}（北京时间）", ""]
    if body:
        lines.append(str(body))
    else:
        lines.append("> 未能获取正文内容。")
    lines.append("")
    return "\n".join(lines)


def write_outputs(report: Dict[str, Any], out_dir: str, base_name: Optional[str] = None) -> Dict[str, str]:
    out_path = Path(out_dir)
    out_path.mkdir(parents=True, exist_ok=True)
    inp = report.get("input") or {}
    base = sanitize_filename(base_name or f"{inp.get('group')}_{inp.get('book')}_{inp.get('doc')}")
    json_path = out_path / f"{base}.report.json"
    md_path = out_path / f"{base}.report.md"
    article_path = out_path / f"{base}.article.md"
    md_text = render_markdown(report, article_filename=article_path.name)
    article_text = build_article_markdown(report)
    report.setdefault("outputs", {})["markdown"] = md_path.name
    report["outputs"]["article_markdown"] = article_path.name
    report["outputs"]["json"] = json_path.name
    json_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    md_path.write_text(md_text, encoding="utf-8")
    article_path.write_text(article_text, encoding="utf-8")
    return {"json": str(json_path), "markdown": str(md_path), "article": str(article_path)}


def print_summary(report: Dict[str, Any], paths: Optional[Dict[str, str]] = None) -> None:
    art = report.get("article") or {}
    users = report.get("users") or []
    inter = report.get("interactions") or {}
    versions = report.get("versions") or {}
    known = sum(1 for u in users if u.get("department_status") == "known")
    not_filled = sum(1 for u in users if u.get("department_status") == "not_filled")
    unknown = sum(1 for u in users if u.get("department_status") == "unknown")
    print(f"[完成] {art.get('title') or '(无标题)'}（文档 ID {art.get('id')}）")
    print(f"  互动：阅读 {art.get('read_count') if art.get('read_count') is not None else '未获取'} · 点赞 {art.get('likes_count')} · 评论 {art.get('comments_count')} · 历史版本 {versions.get('count') if versions.get('ok') else '未获取'} · 贡献者 {(report.get('contributors') or {}).get('count', 0)}")
    print(f"  用户：共 {len(users)} 位（部门：已知 {known} / 未填写 {not_filled} / 未知 {unknown}）")
    r_sum = ((inter.get("readers") or {}).get("summary") or {})
    if r_sum.get("visitor_count") or r_sum.get("visit_records"):
        line = f"  读者：{r_sum.get('visitor_count', 0)} 位 · 可见阅读记录 {r_sum.get('visit_records', 0)} 条"
        if r_sum.get("pv_records_truncated"):
            line += f"（总阅读 {r_sum.get('pv')}，接口仅返回最近记录）"
        if r_sum.get("first_read_at") and r_sum.get("last_read_at"):
            line += f" · 时间范围 {fmt_time(r_sum.get('first_read_at'))} 至 {fmt_time(r_sum.get('last_read_at'))}（北京时间，按时间倒序见读者页/报告）"
        print(line)
    if paths:
        print("  输出文件：")
        for key, label in (("json", "JSON 报告"), ("markdown", "Markdown 报告"), ("article", "正文 Markdown")):
            if paths.get(key):
                print(f"    - {label}：{paths[key]}")
    for cap in report.get("capabilities") or []:
        if not cap.get("ok") and cap.get("http_status") and cap.get("label", "").startswith(("官方 v2", "Web · 读者明细", "Web · 评论", "Web · 互动用户")):
            hint = cap.get("hint") or cap.get("message") or ""
            print(f"  提示：{cap.get('label')} -> HTTP {cap.get('http_status')} {cap.get('message') or ''}{('；' + hint) if hint else ''}")


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog=TOOL_NAME,
        description="语雀文章只读分析工具：输入文章链接，抓取正文/评论/点赞/历史版本并汇总涉及用户（只发送 GET）。",
    )
    p.add_argument("url", help="语雀文章链接，例如 https://pkuschool.yuque.com/tqpgmr/helloswx/myxlf")
    p.add_argument("--token", default=None, help=f"语雀 Token（默认读取环境变量 {TOKEN_ENV} 或 .env；不会写入输出）")
    p.add_argument("--cookie", default=None, help=f"可选：浏览器 Cookie 原始字符串（默认读取 {COOKIE_ENV} 或 .env），用于读取组织内部门（departments）与读者明细")
    p.add_argument("--out-dir", default="out", help="输出目录（默认 out）")
    p.add_argument("--no-enrich-users", action="store_true", help="跳过逐用户资料补全（更快，但部门/职位/所在地等为未知）")
    p.add_argument("--enrich-workers", type=int, default=DEFAULT_ENRICH_WORKERS, help=f"用户资料补全的并发 GET 数（默认 {DEFAULT_ENRICH_WORKERS}）")
    p.add_argument("--workers", type=int, default=4, help="独立接口 / 历史版本详情 / 读者明细等并发 GET 数（默认 4）")
    p.add_argument("--readers", choices=["auto", "on", "off"], default="auto", help="读者明细探测策略：auto=有凭据时尝试（默认），on=总是尝试，off=不尝试")
    p.add_argument("--no-extra-actions", action="store_true", help="不尝试 watch/follow 互动用户列表")
    p.add_argument("--version-detail-count", type=int, default=0, help="额外抓取最近 N 个历史版本的详情（含正文，默认 0）")
    p.add_argument("--group-stats", action="store_true", help="额外尝试团队统计接口（需要 statistic:read）")
    p.add_argument("--group-members", action="store_true", help="额外尝试团队成员列表（需要 group:read）")
    p.add_argument("--max-pages", type=int, default=10, help="分页接口最多抓取的页数（每页 100 条，默认 10）")
    p.add_argument("--delay", type=float, default=DEFAULT_REQUEST_DELAY, help=f"全局最小请求间隔秒数（默认 {DEFAULT_REQUEST_DELAY}；遇 429 会自动放慢）")
    p.add_argument("--timeout", type=float, default=25.0, help="单次请求超时秒数（默认 25）")
    p.add_argument("--max-retries", type=int, default=3, help="429/5xx/网络错误的重试次数（默认 3）")
    p.add_argument("--base-url", default=API_BASE, help=argparse.SUPPRESS)
    p.add_argument("-v", "--verbose", action="store_true", help="在 stderr 打印每次 GET 请求（不含 Token/Cookie）")
    return p


def main(argv: Optional[List[str]] = None) -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[attr-defined]
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[attr-defined]
    except Exception:
        pass
    load_dotenv_files()
    parser = build_parser()
    args = parser.parse_args(argv)
    token = args.token if args.token is not None else os.environ.get(TOKEN_ENV)
    cookie = args.cookie if args.cookie is not None else os.environ.get(COOKIE_ENV)
    try:
        ref = parse_article_url(args.url)
    except ValueError as e:
        print(f"链接解析失败：{e}", file=sys.stderr)
        return 2
    client = HttpClient(
        base_url=args.base_url, token=token, cookie=cookie,
        referer=ref.canonical_url, origin=f"{ref.scheme}://{ref.host}",
        timeout=args.timeout, delay=args.delay, max_retries=args.max_retries, verbose=args.verbose,
    )
    inspector = Inspector(
        ref, client, max_pages=args.max_pages, enrich_users=not args.no_enrich_users,
        readers_mode=args.readers, version_detail_count=args.version_detail_count,
        include_extra_actions=not args.no_extra_actions,
        group_stats=args.group_stats, group_members=args.group_members,
        enrich_workers=args.enrich_workers, workers=args.workers,
        progress=(lambda msg: print(f"  · {msg}")) if not args.verbose else None,
    )
    try:
        report = inspector.run()
    except YuqueError as e:
        print(f"抓取失败：{e}", file=sys.stderr)
        return 1
    except HttpError as e:
        print(f"抓取失败：HTTP {e.status} {e.message}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("已取消。", file=sys.stderr)
        return 130
    paths = write_outputs(report, args.out_dir)
    # 写回 outputs 后重写 JSON（包含 outputs 字段）
    try:
        Path(paths["json"]).write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    except OSError:
        pass
    print_summary(report, paths)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
