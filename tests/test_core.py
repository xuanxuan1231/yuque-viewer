# -*- coding: utf-8 -*-
"""标准库单元测试：不访问外部网络。

运行：
    python -m unittest discover -s tests -v
"""

from __future__ import annotations

import importlib.util
import io
import json
import os
import sys
import threading
import time
import unittest
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import web_server  # noqa: E402
import yuque_reader as core  # noqa: E402

FAKE_TOKEN = "tok_unit_test_never_real_7f3a"
FAKE_COOKIE = "cookie_unit_test_never_real_9c1d"
SAMPLE_URL = "https://pkuschool.yuque.com/tqpgmr/helloswx/myxlf"


# ---------------------------------------------------------------------------
# 测试夹具
# ---------------------------------------------------------------------------

class FakeResponse:
    """模拟 urllib.request.urlopen 返回的上下文管理器。"""

    def __init__(self, body: bytes = b"{}", status: int = 200) -> None:
        self._body = body
        self.status = status

    def read(self) -> bytes:
        return self._body

    def __enter__(self) -> "FakeResponse":
        return self

    def __exit__(self, *exc: object) -> bool:
        return False


def make_user_101() -> dict:
    return {
        "id": 101,
        "login": "alice",
        "name": "Alice",
        "display_name": "Alice",
        "url": "https://www.yuque.com/alice",
        "avatar_url": None,
        "description": "作者简介",
        "department": "示例组织",
        "departments": ["示例组织", "示例组织-研发部"],
        "departments_display": ["示例组织", "示例组织 - 研发部"],
        "department_status": "known",
        "department_note": None,
        "department_source": "web.org_profile.departments",
        "org_name": "Alice（组织）",
        "job_title": "工程师",
        "location": "北京",
        "following_count": 3,
        "followers_count": 5,
        "account_created_at": "2024-01-01T00:00:00Z",
        "account_updated_at": None,
        "work_id": None,
        "organization_id": None,
        "public": 1,
        "account_status": 1,
        "is_paid": False,
        "member_level": 0,
        "team_role": "owner",
        "roles": ["文档作者", "历史版本发布者", "评论者", "点赞者"],
        "involvement_summary": "文档作者、历史版本发布者、评论者、点赞者",
        "involvements": [
            {"role": "文档作者", "detail": None, "source": "web.doc.user"},
            {"role": "历史版本发布者", "detail": "发布 1 个版本", "source": "v2.doc_versions"},
            {"role": "评论者", "detail": "发表 1 条评论", "source": "web.comment.user"},
            {"role": "点赞者", "detail": "点赞时间：2026-01-02 10:00:00（北京时间）", "source": "web.actions.like.user"},
        ],
        "organizations": [{"name": "示例组织"}],
        "groups": [],
        "enrichment_errors": {},
        "field_sources": {},
        "sources": {
            "web.doc.user": {"id": 101, "login": "alice", "name": "Alice"},
            "web.actions.like.user": {"id": 101, "login": "alice", "name": "Alice", "action_created_at": "2026-01-02T02:00:00Z"},
        },
    }


def make_user_102() -> dict:
    return {
        "id": 102,
        "login": "bob",
        "name": "Bob",
        "display_name": "Bob",
        "url": "https://www.yuque.com/bob",
        "avatar_url": None,
        "description": "",
        "department": None,
        "departments": [],
        "departments_display": [],
        "department_status": "not_filled",
        "department_note": "组织内资料返回的 departments 为空（用户未填写部门或未加入部门）",
        "department_source": "web.org_profile.departments",
        "org_name": "Bob（组织）",
        "job_title": None,
        "location": None,
        "following_count": 0,
        "followers_count": 0,
        "account_created_at": "2024-02-01T00:00:00Z",
        "account_updated_at": None,
        "work_id": None,
        "organization_id": None,
        "public": 1,
        "account_status": 1,
        "is_paid": None,
        "member_level": None,
        "team_role": None,
        "roles": ["评论者", "点赞者"],
        "involvement_summary": "评论者、点赞者",
        "involvements": [
            {"role": "评论者", "detail": "发表 1 条评论", "source": "web.comment.user"},
            {"role": "点赞者", "detail": None, "source": "web.actions.like.user"},
        ],
        "organizations": None,
        "groups": None,
        "enrichment_errors": {},
        "field_sources": {},
        "sources": {
            "web.comment.user": {"id": 102, "login": "bob", "name": "Bob"},
            "web.actions.like.user": {"id": 102, "login": "bob", "name": "Bob", "action_created_at": "2026-01-02T01:00:00Z"},
        },
    }


def make_report() -> dict:
    return {
        "meta": {
            "tool": core.TOOL_NAME,
            "tool_version": core.TOOL_VERSION,
            "generated_at": "2026-01-02T04:00:00Z",
            "generated_at_beijing": "2026-01-02 12:00:00",
            "read_only": True,
            "token_configured": True,
            "cookie_configured": False,
            "api_base": core.API_BASE,
            "request_count": 4,
            "duration_seconds": 1.25,
        },
        "input": {
            "url": SAMPLE_URL,
            "host": "pkuschool.yuque.com",
            "group": "tqpgmr",
            "book": "helloswx",
            "doc": "myxlf",
        },
        "article": {
            "id": 1,
            "slug": "myxlf",
            "title": "测试文章",
            "description": "示例摘要",
            "author_id": 101,
            "last_editor_id": 101,
            "format": "lake",
            "word_count": 12,
            "read_count": 10,
            "likes_count": 2,
            "comments_count": 1,
            "public": 1,
            "status": 1,
            "tags": [],
            "created_at": "2026-01-01T00:00:00Z",
            "updated_at": "2026-01-02T03:00:00Z",
            "content_updated_at": "2026-01-02T03:00:00Z",
            "first_published_at": "2026-01-01T01:00:00Z",
            "latest_version_id": 99,
            "draft_version": 1,
            "region": "北京",
            "body_markdown": "# 正文\n\n这是**测试**正文。\n\n[示例链接](https://example.com/a)",
            "body_html": "<p>这是<strong>测试</strong>正文。</p>",
            "plain_text": "这是测试正文。",
            "excerpt": "这是测试正文。",
            "links": [{"url": "https://example.com/a", "text": "示例链接"}],
            "images": [],
            "mentioned_user_ids": [],
            "urls": {"canonical": SAMPLE_URL},
        },
        "book": {
            "id": 2,
            "name": "示例知识库",
            "slug": "helloswx",
            "items_count": 3,
            "public": 1,
            "creator_id": 101,
            "created_at": "2025-12-01T00:00:00Z",
            "updated_at": "2026-01-02T03:00:00Z",
            "url": "https://pkuschool.yuque.com/tqpgmr/helloswx",
        },
        "group": {
            "id": 3,
            "name": "示例团队",
            "login": "tqpgmr",
            "members_count": 10,
            "books_count": 2,
            "owner_id": 101,
            "created_at": "2025-11-01T00:00:00Z",
            "url": "https://pkuschool.yuque.com/tqpgmr",
        },
        "organization": {
            "id": 4,
            "name": "示例组织",
            "login": "pkuschool",
            "host": "https://pkuschool.yuque.com",
        },
        "toc": {
            "ok": True,
            "total": 1,
            "position": {
                "index": 1,
                "uuid": "u1",
                "parent_chain": [],
                "siblings": [{"title": "测试文章", "is_current": True}],
            },
            "items": [{"uuid": "u1", "title": "测试文章", "depth": 1, "slug": "myxlf"}],
        },
        "contributors": {"ok": True, "count": 2, "items": [{"id": 101}, {"id": 102}]},
        "versions": {
            "ok": True,
            "count": 1,
            "items": [{"id": 99, "title": "测试文章", "user_id": 101, "created_at": "2026-01-02T03:00:00Z"}],
            "details": [],
        },
        "interactions": {
            "read_count": 10,
            "likes": {
                "ok": True,
                "reported_count": 2,
                "fetched_count": 2,
                "items": [
                    {"id": 101, "login": "alice", "name": "Alice", "action_created_at": "2026-01-02T02:00:00Z"},
                    {"id": 102, "login": "bob", "name": "Bob", "action_created_at": "2026-01-02T01:00:00Z"},
                ],
            },
            "watch": {"ok": True, "fetched_count": 0, "items": []},
            "follow": {"ok": True, "fetched_count": 0, "items": []},
            "comments": {
                "ok": True,
                "fetched_count": 1,
                "items": [
                    {
                        "id": 500,
                        "parent_id": None,
                        "user_id": 102,
                        "to_user_id": None,
                        "created_at": "2026-01-02T02:30:00Z",
                        "updated_at": None,
                        "likes_count": 1,
                        "text": "很有帮助",
                        "links": [],
                    }
                ],
            },
            "readers": {
                "ok": False,
                "endpoints": {
                    "pv_list": {"ok": False, "status": 401, "message": "Unauthorized", "hint": "需要 Cookie"}
                },
            },
        },
        "group_statistics": None,
        "group_members": None,
        "users": [make_user_101(), make_user_102()],
        "capabilities": [
            {
                "label": "官方 v2 · 文档详情与正文", "method": "GET",
                "path": "/api/v2/repos/tqpgmr/helloswx/docs/myxlf", "query": {},
                "ok": True, "http_status": 200, "message": None, "count": None,
                "note": None, "hint": None,
            },
            {
                "label": "Web · 读者明细 pv_list", "method": "GET",
                "path": "/api/docs/1/pv_list", "query": {},
                "ok": False, "http_status": 401, "message": "Unauthorized", "count": None,
                "note": None, "hint": "需要登录 Cookie 与文档管理权限",
            },
            {
                "label": "团队统计", "method": "GET",
                "path": "/api/v2/groups/tqpgmr/statistics", "query": {},
                "ok": False, "http_status": None, "message": "未尝试", "count": None,
                "note": None, "hint": None,
            },
            {
                "label": core.ORG_PROFILE_LABEL, "method": "GET",
                "path": "https://pkuschool.yuque.com/api/users/{uid}/profile", "query": {},
                "ok": False, "http_status": None, "message": "未尝试", "count": None,
                "note": "未配置登录 Cookie；组织内部门 departments 只在登录会话中返回",
                "hint": "在「高级选项 → Cookie」或环境变量 YUQUE_COOKIE 中填写浏览器 Cookie 后重试。",
            },
        ],
        "request_log": [
            {"label": "公开页面 HTML", "method": "GET", "url": SAMPLE_URL, "status": 200, "ok": True, "bytes": 1234},
        ],
        "outputs": {},
    }


# ---------------------------------------------------------------------------
# 链接解析
# ---------------------------------------------------------------------------

class TestParseArticleUrl(unittest.TestCase):
    def test_standard_url(self) -> None:
        ref = core.parse_article_url(SAMPLE_URL)
        self.assertEqual(ref.host, "pkuschool.yuque.com")
        self.assertEqual((ref.group, ref.book, ref.doc), ("tqpgmr", "helloswx", "myxlf"))
        self.assertEqual(ref.canonical_url, SAMPLE_URL)
        self.assertEqual(ref.www_url, "https://www.yuque.com/tqpgmr/helloswx/myxlf")

    def test_adds_scheme_and_strips_query_fragment(self) -> None:
        ref = core.parse_article_url("PKUSCHOOL.yuque.com/tqpgmr/helloswx/myxlf?view=doc#section")
        self.assertEqual(ref.scheme, "https")
        self.assertEqual(ref.host, "pkuschool.yuque.com")
        self.assertEqual(ref.canonical_url, "https://pkuschool.yuque.com/tqpgmr/helloswx/myxlf")

    def test_percent_encoded_path(self) -> None:
        ref = core.parse_article_url("https://demo.yuque.com/%E5%9B%A2%E9%98%9F/book/doc/extra")
        self.assertEqual((ref.group, ref.book, ref.doc), ("团队", "book", "doc"))

    def test_rejects_non_yuque_host(self) -> None:
        for url in ("https://example.com/a/b/c", "https://yuque.com.evil.example/a/b/c", "https://notyuque.com/a/b/c"):
            with self.subTest(url=url):
                with self.assertRaises(ValueError):
                    core.parse_article_url(url)

    def test_rejects_short_or_empty(self) -> None:
        for url in ("", "   ", "https://demo.yuque.com/onlytwo/parts", "https://demo.yuque.com/"):
            with self.subTest(url=url):
                with self.assertRaises(ValueError):
                    core.parse_article_url(url)


# ---------------------------------------------------------------------------
# 解析与提取
# ---------------------------------------------------------------------------

class TestExtraction(unittest.TestCase):
    def test_extract_appdata_encoded(self) -> None:
        payload = {"doc": {"id": 7, "title": "测试 & 文档"}, "book": {"name": "知识库"}}
        encoded = urllib.parse.quote(json.dumps(payload, ensure_ascii=False))
        html = (
            "<html><script>window.appData = JSON.parse(decodeURIComponent(\""
            + encoded + "\"));</script></html>"
        )
        self.assertEqual(core.extract_appdata(html), payload)

    def test_extract_appdata_plain_assignment(self) -> None:
        html = "<script>window.appData = {\"doc\": {\"id\": 8}, \"n\": 1}; window.other = 2;</script>"
        self.assertEqual(core.extract_appdata(html), {"doc": {"id": 8}, "n": 1})

    def test_extract_appdata_missing_or_invalid(self) -> None:
        self.assertIsNone(core.extract_appdata(""))
        self.assertIsNone(core.extract_appdata("<html><body>没有数据</body></html>"))
        self.assertIsNone(core.extract_appdata("window.appData = JSON.parse(decodeURIComponent('%E0%A4%A'));"))
        self.assertIsNone(core.extract_appdata("window.appData = not-json;"))

    def test_extract_content_skips_scripts_and_dedupes(self) -> None:
        html = (
            "<div><p>Hello <b>world</b></p>"
            "<script>alert('x')</script><style>.x{color:red}</style>"
            "<a href='https://a.example/x'>Link <span>text</span></a>"
            "<a href='https://a.example/x'>重复链接</a>"
            "<a href='javascript:void(0)'>忽略脚本链接</a>"
            "<img src='https://img.example/1.png' alt='One'>"
            "<img data-src='https://img.example/2.png' title='Two'>"
            "<img src='https://img.example/1.png' alt='重复图片'>"
            "</div>"
        )
        out = core.extract_content(html)
        self.assertIn("Hello world", out["text"])
        self.assertIn("Link text", out["text"])
        self.assertNotIn("alert", out["text"])
        self.assertNotIn("color:red", out["text"])
        self.assertEqual(out["links"], [{"url": "https://a.example/x", "text": "Link text"}])
        self.assertEqual(
            out["images"],
            [
                {"url": "https://img.example/1.png", "alt": "One"},
                {"url": "https://img.example/2.png", "alt": "Two"},
            ],
        )

    def test_extract_content_empty(self) -> None:
        self.assertEqual(core.extract_content(None), {"text": "", "links": [], "images": []})
        self.assertEqual(core.extract_content(""), {"text": "", "links": [], "images": []})

    def test_extract_markdown_assets(self) -> None:
        md = (
            "![封面](https://img.example/cover.png) 和 ![封面重复](https://img.example/cover.png)\n"
            "[文档](https://example.com/doc) 以及 [文档重复](https://example.com/doc) 和 [带标题](https://example.com/doc2 \"标题\")\n"
            "普通文本没有资源。"
        )
        out = core.extract_markdown_assets(md)
        self.assertEqual(out["images"], [{"url": "https://img.example/cover.png", "alt": "封面"}])
        self.assertEqual(
            out["links"],
            [
                {"url": "https://example.com/doc", "text": "文档"},
                {"url": "https://example.com/doc2", "text": "带标题"},
            ],
        )
        self.assertEqual(core.extract_markdown_assets(None), {"links": [], "images": []})

    def test_deep_extract_users(self) -> None:
        obj = {
            "data": [
                {"id": 1, "login": "alice", "name": "Alice"},
                {"id": 1, "login": "alice-new", "name": "Alice New"},
                {"id": 2, "login": "grp", "name": "团队", "type": "Group"},
                {"id": 3, "type": "User", "name": "No Login"},
                {"id": 4, "name": "无类型无登录名"},
                {"id": 5, "login": "book", "type": "Book"},
                {"nested": {"items": [{"id": 6, "login": "bob", "name": "Bob"}]}},
            ]
        }
        found = core.deep_extract_users(obj)
        self.assertEqual([u["id"] for u in found], [1, 3, 6])
        self.assertEqual(found[0]["login"], "alice")  # 同一 ID 保留首次出现的快照

    def test_deep_find_strings(self) -> None:
        obj = {
            "a": {"department": "研发部", "department_name": "平台部"},
            "b": [{"nested": {"dept_name": "  "}}, {"nested": {"department": "运营部"}}],
            "c": "department",
        }
        self.assertEqual(core.deep_find_strings(obj, ("department", "department_name", "dept_name")), ["研发部", "平台部", "运营部"])


# ---------------------------------------------------------------------------
# 只读 HTTP 客户端
# ---------------------------------------------------------------------------

class TestHttpClientReadOnly(unittest.TestCase):
    def test_has_no_write_methods(self) -> None:
        client = core.HttpClient(delay=0)
        for name in ("post", "put", "patch", "delete", "request", "upload"):
            self.assertFalse(hasattr(client, name), f"HttpClient 不应提供 {name}")
        self.assertTrue(callable(client.get_json))
        self.assertTrue(callable(client.get_text))

    def test_credential_input_normalization(self) -> None:
        client = core.HttpClient(token="  x-auth-token:  tok_abc123 \n", cookie="Cookie: a=1;\n b=2 ", delay=0)
        self.assertEqual(client.token, "tok_abc123")
        self.assertIsNotNone(client.cookie)
        self.assertTrue(client.cookie.startswith("a=1;"))
        self.assertIn("b=2", client.cookie)
        self.assertNotIn("\n", client.cookie)
        self.assertNotIn("\r", client.cookie)
        self.assertIsNone(core.HttpClient(token=" \n ", cookie=" \n ", delay=0).cookie)
        self.assertIsNone(core.HttpClient(token=" \n ", cookie=" \n ", delay=0).token)

    def test_get_json_sends_get_with_token_header_only(self) -> None:
        captured = []

        def fake_urlopen(req, timeout=None):
            captured.append(req)
            return FakeResponse(b'{"data": [1, 2, 3]}', 200)

        client = core.HttpClient(token=FAKE_TOKEN, cookie=FAKE_COOKIE, delay=0, max_retries=1, keepalive=False)
        with mock.patch.object(core.urllib.request, "urlopen", side_effect=fake_urlopen):
            data = client.get_json("/api/v2/test", {"q": "a b", "skip": None}, label="单测接口")

        self.assertEqual(data, {"data": [1, 2, 3]})
        self.assertEqual(len(captured), 1)
        req = captured[0]
        self.assertEqual(req.get_method(), "GET")
        self.assertEqual(req.data, None)
        self.assertIn("/api/v2/test?q=a+b", req.full_url)
        self.assertNotIn("skip", req.full_url)
        self.assertEqual(req.get_header("X-auth-token"), FAKE_TOKEN)
        self.assertEqual(req.get_header("Cookie"), FAKE_COOKIE)
        self.assertNotIn(FAKE_TOKEN, req.full_url)
        log_text = json.dumps(client.request_log, ensure_ascii=False)
        self.assertNotIn(FAKE_TOKEN, log_text)
        self.assertNotIn(FAKE_COOKIE, log_text)
        self.assertEqual(client.request_log[0]["method"], "GET")
        self.assertTrue(client.request_log[0]["ok"])
        self.assertEqual(client.request_log[0]["status"], 200)

    def test_auth_false_sends_cookie_but_not_token(self) -> None:
        captured = []

        def fake_urlopen(req, timeout=None):
            captured.append(req)
            return FakeResponse(b'{"data": {"departments": ["\\u5317\\u5927\\u9644\\u4e2d"]}}', 200)

        client = core.HttpClient(token=FAKE_TOKEN, cookie=FAKE_COOKIE, delay=0, max_retries=1, keepalive=False)
        with mock.patch.object(core.urllib.request, "urlopen", side_effect=fake_urlopen):
            data = client.get_json("https://org.example.yuque.com/api/users/1/profile", label="组织内资料", auth=False)

        self.assertEqual(data["data"]["departments"], ["北大附中"])
        req = captured[0]
        self.assertEqual(req.get_method(), "GET")
        self.assertEqual(req.data, None)
        self.assertEqual(req.full_url, "https://org.example.yuque.com/api/users/1/profile")
        self.assertIsNone(req.get_header("X-auth-token"))
        self.assertEqual(req.get_header("Cookie"), FAKE_COOKIE)
        self.assertNotIn(FAKE_TOKEN, json.dumps(client.request_log, ensure_ascii=False))
        self.assertNotIn(FAKE_COOKIE, json.dumps(client.request_log, ensure_ascii=False))

    def test_401_raises_without_retry_and_parses_error_message(self) -> None:
        def fake_urlopen(req, timeout=None):
            raise urllib.error.HTTPError(
                req.full_url, 401, "Unauthorized", hdrs=None, fp=io.BytesIO(b'{"message":"invalid token"}')
            )

        client = core.HttpClient(token=FAKE_TOKEN, delay=0, max_retries=3, keepalive=False)
        with mock.patch.object(core.urllib.request, "urlopen", side_effect=fake_urlopen) as mocked:
            with self.assertRaises(core.HttpError) as ctx:
                client.get_json("/api/v2/user", label="身份")

        self.assertEqual(ctx.exception.status, 401)
        self.assertEqual(ctx.exception.message, "invalid token")
        self.assertEqual(mocked.call_count, 1)  # 401 不重试
        self.assertEqual(len(client.request_log), 1)
        self.assertFalse(client.request_log[0]["ok"])
        self.assertEqual(client.request_log[0]["status"], 401)
        self.assertNotIn(FAKE_TOKEN, json.dumps(client.request_log, ensure_ascii=False))

    def test_5xx_retries_then_succeeds(self) -> None:
        calls = {"n": 0}

        def fake_urlopen(req, timeout=None):
            calls["n"] += 1
            if calls["n"] == 1:
                raise urllib.error.HTTPError(
                    req.full_url, 502, "Bad Gateway", hdrs=None, fp=io.BytesIO(b"upstream down")
                )
            return FakeResponse(b'{"ok": true}', 200)

        client = core.HttpClient(delay=0, max_retries=3, keepalive=False)
        with mock.patch.object(core.urllib.request, "urlopen", side_effect=fake_urlopen), \
                mock.patch.object(core.time, "sleep") as sleeper:
            data = client.get_json("/api/v2/retry", label="重试接口")

        self.assertEqual(data, {"ok": True})
        self.assertEqual(calls["n"], 2)
        self.assertEqual([x["status"] for x in client.request_log], [502, 200])
        self.assertEqual([x["ok"] for x in client.request_log], [False, True])
        self.assertTrue(sleeper.called)

    def test_get_text_decodes_utf8(self) -> None:
        html = "<html><body>中文页面</body></html>"
        client = core.HttpClient(delay=0, max_retries=1, keepalive=False)
        with mock.patch.object(core.urllib.request, "urlopen", return_value=FakeResponse(html.encode("utf-8"), 200)) as mocked:
            text = client.get_text("https://demo.yuque.com/team/book/doc", label="公开页面")
        self.assertEqual(text, html)
        self.assertEqual(mocked.call_args[0][0].get_method(), "GET")

    def test_deadline_prevents_new_requests(self) -> None:
        client = core.HttpClient(delay=0, max_retries=1, deadline=time.monotonic() - 1, keepalive=False)
        with mock.patch.object(core.urllib.request, "urlopen") as mocked:
            with self.assertRaises(core.HttpError) as ctx:
                client.get_json("/api/v2/test", label="超时预算")
        self.assertEqual(mocked.call_count, 0)
        self.assertIn("时间预算", ctx.exception.message)

    def test_keepalive_reuses_connection_for_api_get(self) -> None:
        class DummySock:
            def __init__(self) -> None:
                self.timeouts = []

            def settimeout(self, t) -> None:
                self.timeouts.append(t)

        class DummyResp:
            status = 200
            will_close = False
            headers = {}

            def __init__(self, body: bytes) -> None:
                self._body = body

            def read(self) -> bytes:
                return self._body

        class DummyConn:
            def __init__(self, scheme, host, port, timeout):
                self.scheme, self.host, self.port = scheme, host, port
                self.sock = DummySock()
                self.requests = []
                self.closed = 0
                self.timeout = timeout

            def request(self, method, path, headers=None):
                self.requests.append((method, path, dict(headers or {})))

            def getresponse(self):
                return DummyResp(b'{"data": {"ok": true}}')

            def close(self):
                self.closed += 1

        created = []

        def fake_new(client, scheme, host, port, timeout):
            conn = DummyConn(scheme, host, port, timeout)
            created.append(conn)
            return conn

        client = core.HttpClient(token=FAKE_TOKEN, cookie=FAKE_COOKIE, delay=0, max_retries=1)
        client._proxy_checked = True
        client._proxy_map = {}
        with mock.patch.object(core.HttpClient, "_new_connection", fake_new):
            first = client.get_json("/api/users/1/profile", label="用户1")
            second = client.get_json("/api/users/2/profile", label="用户1")
        self.assertEqual(first, {"data": {"ok": True}})
        self.assertEqual(second, {"data": {"ok": True}})
        self.assertEqual(len(created), 1)
        conn = created[0]
        self.assertEqual([r[0] for r in conn.requests], ["GET", "GET"])
        self.assertEqual([r[1] for r in conn.requests], ["/api/users/1/profile", "/api/users/2/profile"])
        self.assertEqual(conn.requests[0][2].get("X-Auth-Token"), FAKE_TOKEN)
        self.assertEqual(conn.requests[0][2].get("Cookie"), FAKE_COOKIE)
        self.assertEqual(conn.closed, 0)
        self.assertNotIn(FAKE_TOKEN, json.dumps(client.request_log, ensure_ascii=False))
        self.assertNotIn(FAKE_COOKIE, json.dumps(client.request_log, ensure_ascii=False))

    def test_keepalive_retries_once_on_stale_connection(self) -> None:
        class DummySock:
            def settimeout(self, t) -> None:
                pass

        class DummyResp:
            status = 200
            will_close = False
            headers = {}

            def __init__(self, body: bytes) -> None:
                self._body = body

            def read(self) -> bytes:
                return self._body

        class FlakyConn:
            def __init__(self, index: int):
                self.index = index
                self.sock = DummySock()
                self.calls = 0
                self.closed = 0
                self.timeout = 10

            def request(self, method, path, headers=None):
                self.calls += 1
                if self.index == 1 and self.calls == 2:
                    raise core.http.client.RemoteDisconnected("stale keep-alive")

            def getresponse(self):
                return DummyResp(b'{"ok": true}')

            def close(self):
                self.closed += 1

        created = []

        def fake_new(client, scheme, host, port, timeout):
            conn = FlakyConn(len(created) + 1)
            created.append(conn)
            return conn

        client = core.HttpClient(delay=0, max_retries=1, keepalive=True)
        client._proxy_checked = True
        client._proxy_map = {}
        with mock.patch.object(core.HttpClient, "_new_connection", fake_new):
            self.assertEqual(client.get_json("/api/users/1/profile"), {"ok": True})
            self.assertEqual(client.get_json("/api/users/2/profile"), {"ok": True})
        self.assertEqual(len(created), 2)
        self.assertEqual(created[0].closed, 1)
        self.assertEqual(created[1].calls, 1)

    def test_429_pauses_globally_and_slows_delay(self) -> None:
        headers = {"Retry-After": "1"}
        calls = {"n": 0}

        def fake_open(url, req_headers, timeout):
            calls["n"] += 1
            if calls["n"] == 1:
                raise core._HTTPStatusError(429, headers, b'{"message":"too many requests"}', url)
            return 200, b'{"ok": true}'

        client = core.HttpClient(delay=0.01, max_retries=3, keepalive=False)
        with mock.patch.object(client, "_open_url", side_effect=fake_open), \
                mock.patch.object(core.time, "sleep") as sleeper:
            data = client.get_json("/api/users/1/profile")
        self.assertEqual(data, {"ok": True})
        self.assertEqual(calls["n"], 2)
        self.assertEqual(client.delay, 0.02)
        sleeps = [call.args[0] for call in sleeper.call_args_list if call.args]
        self.assertTrue(any(abs(s - 1.0) < 1e-6 for s in sleeps), sleeps)
        self.assertEqual([x["status"] for x in client.request_log], [429, 200])


# ---------------------------------------------------------------------------
# 用户合并、部门状态与资料补全
# ---------------------------------------------------------------------------

class TestUserMerge(unittest.TestCase):
    def setUp(self) -> None:
        self.ref = core.parse_article_url(SAMPLE_URL)
        self.base = core.InspectorBase(self.ref, core.HttpClient(delay=0), enrich_users=True, enrich_workers=1)

    def test_org_host_validation(self) -> None:
        self.assertEqual(core.is_yuque_subdomain_host("https://pkuschool.yuque.com/"), "https://pkuschool.yuque.com")
        self.assertEqual(core.is_yuque_subdomain_host("https://pkuschool.yuque.com/some/path"), "https://pkuschool.yuque.com")
        for bad in ("http://pkuschool.yuque.com", "https://evil.example.com", "https://yuque.com.evil.example",
                    "https://notyuque.com", "", None, "javascript:alert(1)"):
            with self.subTest(bad=bad):
                self.assertIsNone(core.is_yuque_subdomain_host(bad))

    def test_fmt_department_and_org_profile_fields(self) -> None:
        self.assertEqual(core.fmt_department("北大附中-教师-高中部"), "北大附中 - 教师 - 高中部")
        self.assertEqual(core.fmt_department("北大附中 - 教师 - 高中部"), "北大附中 - 教师 - 高中部")
        self.assertEqual(core.fmt_department("北大附中"), "北大附中")
        self.assertEqual(core.fmt_department(""), "")
        self.assertEqual(core.fmt_department(None), "")
        self.assertEqual(core.clean_department_list(["A", " A ", "A-B", "", None, 3, "A-B"]), ["A", "A-B"])
        self.assertFalse(core.org_profile_has_fields({"_serializer": "web.user_profile"}))
        self.assertFalse(core.org_profile_has_fields(None))
        self.assertTrue(core.org_profile_has_fields({"isPublicUser": True}))
        self.assertTrue(core.org_profile_has_fields({"departments": []}))

    def test_merge_department_states_and_priority(self) -> None:
        base = self.base
        # id=1：同一用户来自两个来源；组织内 profile（Cookie 模式）优先于公开资料
        base.register_user(
            {"id": 1, "login": "alice_old", "name": "Alice Old", "department": "不应直接采信的部门字段"},
            "web.comment.user", "评论者", "发表 2 条评论",
        )
        base.register_user({"id": 1, "login": "alice", "name": "Alice", "avatar_url": "https://cdn.example/a.png"}, "web.doc.user", "文档作者")
        base.users[1]["enrich"] = {
            "profile": {"ok": True, "data": {
                "department": "公开部门不应覆盖", "job_title": "公开职位不应覆盖", "location": "上海",
                "following_count": 3, "followers_count": 5, "description": "公开简介不应覆盖",
            }},
            "org_profile": {"ok": True, "data": {
                "departments": ["示例组织", "示例组织-教师-高中部"], "department": "示例组织",
                "job_title": "工程师", "location": "北京", "description": "组织内简介",
                "orgName": "组织内 Alice", "role": 1, "status": 1, "isPublicUser": False,
            }},
            "organizations": {"ok": True, "data": [{"name": "Org"}]},
            "groups": {"ok": True, "data": []},
        }

        # id=2：组织内 profile 正常返回，但 departments 为空 → 未填写
        base.register_user({"id": 2, "login": "bob", "name": "Bob"}, "v2.version.user", "历史版本发布者", "发布 2 个版本")
        base.users[2]["enrich"] = {
            "profile": {"ok": True, "data": {"department": None, "job_title": None, "location": ""}},
            "org_profile": {"ok": True, "data": {
                "departments": [], "department": None, "job_title": None, "location": "",
                "orgName": "组织内 Bob", "role": 1, "status": 1, "isPublicUser": False,
            }},
            "organizations": {"ok": True, "data": []},
            "groups": {"ok": True, "data": []},
        }

        # id=3：仅知其 ID 与角色，没有任何资料 → 未知
        base.register_unknown_user(3, "点赞者", "点赞时间：2026-01-01 00:00:00（北京时间）", "web.actions.like.user")

        # id=4：没有 Cookie（无组织内 profile），但 organizations 原始数据里有部门 → 备用来源，已知
        base.register_unknown_user(4, "读者", None, "readers.pv_list.user")
        base.users[4]["enrich"] = {
            "profile": {"ok": True, "data": {"department": None}},
            "organizations": {"ok": True, "data": [{"name": "Team", "organizationUser": {"department": "运营部"}}]},
        }

        # id=5：公开 profile 查询失败 → 未知，且记录补全异常
        base.register_unknown_user(5, "读者", None, "readers.uv_list.user")
        base.users[5]["enrich"] = {"profile": {"ok": False, "status": 404, "message": "not found"}}

        # id=6：组织内 profile 查询失败（Cookie 失效/无权限）→ 未知
        base.register_unknown_user(6, "读者", None, "readers.context_users.user")
        base.users[6]["enrich"] = {
            "profile": {"ok": True, "data": {"department": None}},
            "org_profile": {"ok": False, "status": 401, "message": "Unauthorized"},
        }

        # id=7：未配置 Cookie，只有公开 profile 且 department 为 null → 未知（不能据此断言“未填写”）
        base.register_unknown_user(7, "读者", None, "readers.pv_list.user")
        base.users[7]["enrich"] = {"profile": {"ok": True, "data": {"department": None, "job_title": None, "location": ""}}}

        # 重复登记同一角色/详情不应产生重复参与记录
        base.add_involvement(1, "文档作者", None, "web.doc.user")
        base.add_involvement(1, "文档作者", None, "web.doc.user")
        base.add_involvement(1, "文档作者", None, "web.doc.user")

        users = base.finalize_users()
        by_id = {u["id"]: u for u in users}
        self.assertEqual([u["id"] for u in users], [1, 2, 3, 4, 5, 6, 7])

        u1 = by_id[1]
        self.assertEqual(u1["login"], "alice")
        self.assertEqual(u1["display_name"], "Alice")
        self.assertEqual(u1["url"], "https://www.yuque.com/alice")
        self.assertEqual(u1["department"], "示例组织")
        self.assertEqual(u1["departments"], ["示例组织", "示例组织-教师-高中部"])
        self.assertEqual(u1["departments_display"], ["示例组织", "示例组织 - 教师 - 高中部"])
        self.assertEqual(u1["department_status"], "known")
        self.assertEqual(u1["department_source"], "web.org_profile.departments")
        self.assertIsNone(u1["department_note"])
        self.assertEqual(u1["org_name"], "组织内 Alice")
        self.assertEqual(u1["job_title"], "工程师")
        self.assertEqual(u1["location"], "北京")
        self.assertEqual(u1["description"], "组织内简介")
        self.assertEqual(u1["field_sources"]["description"], "web.org_profile.description")
        self.assertEqual(u1["field_sources"]["departments"], "web.org_profile.departments")
        self.assertEqual((u1["following_count"], u1["followers_count"]), (3, 5))
        self.assertEqual(u1["organizations"], [{"name": "Org"}])
        self.assertEqual(u1["roles"], ["评论者", "文档作者"])
        self.assertEqual(len(u1["involvements"]), 2)
        self.assertIn("web.doc.user", u1["sources"])
        self.assertIn("web.comment.user", u1["sources"])
        self.assertIn("web.org_profile", u1["sources"])
        self.assertEqual(u1["sources"]["web.org_profile"]["departments"], ["示例组织", "示例组织-教师-高中部"])

        u2 = by_id[2]
        self.assertEqual(u2["department"], None)
        self.assertEqual(u2["departments"], [])
        self.assertEqual(u2["departments_display"], [])
        self.assertEqual(u2["department_status"], "not_filled")
        self.assertIn("departments 为空", u2["department_note"])
        self.assertEqual(u2["org_name"], "组织内 Bob")
        self.assertEqual(u2["job_title"], "")
        self.assertEqual(u2["location"], None)

        u3 = by_id[3]
        self.assertEqual(u3["display_name"], "未知用户（ID 3）")
        self.assertEqual(u3["department_status"], "unknown")
        self.assertEqual(u3["departments"], [])
        self.assertEqual(u3["url"], None)
        self.assertEqual(u3["roles"], ["点赞者"])
        self.assertEqual(u3["involvements"][0]["source"], "web.actions.like.user")

        u4 = by_id[4]
        self.assertEqual(u4["department_status"], "known")
        self.assertEqual(u4["department"], "运营部")
        self.assertEqual(u4["departments"], ["运营部"])
        self.assertEqual(u4["departments_display"], ["运营部"])
        self.assertEqual(u4["department_source"], "organizations/groups 原始字段")

        u5 = by_id[5]
        self.assertEqual(u5["department_status"], "unknown")
        self.assertIn("查询失败：not found", u5["department_note"])
        self.assertIn("HTTP 404: not found", u5["enrichment_errors"]["profile"])

        u6 = by_id[6]
        self.assertEqual(u6["department_status"], "unknown")
        self.assertIn("组织内资料查询失败：Unauthorized", u6["department_note"])
        self.assertEqual(u6["department_source"], "web.org_profile.departments")
        self.assertIn("HTTP 401: Unauthorized", u6["enrichment_errors"]["org_profile"])

        u7 = by_id[7]
        self.assertEqual(u7["department_status"], "unknown")
        self.assertEqual(u7["departments"], [])
        self.assertIn("需配置登录 Cookie", u7["department_note"])
        self.assertEqual(u7["department_source"], "web.profile.department")
        self.assertEqual(u7["job_title"], "")

    def test_enrich_all_users_success(self) -> None:
        calls = []

        class FakeClient:
            def get_json(self, path, params=None, *, label="", auth=True):
                calls.append((path, auth))
                if path.endswith("/profile"):
                    if "/users/9/" in path:
                        return {"data": {"department": "设计部", "job_title": "设计师", "location": "上海"}}
                    return {"data": {"department": None, "job_title": None, "location": ""}}
                if path.endswith("/organizations"):
                    return {"data": [{"name": "Org"}]}
                if path.endswith("/groups"):
                    return {"data": []}
                raise AssertionError("未预期的路径：" + path)

        progress = []
        base = core.InspectorBase(
            self.ref, FakeClient(), enrich_users=True, enrich_workers=1, progress=progress.append,
        )
        base.register_unknown_user(9, "评论者", None, "web.comment.user")
        base.register_unknown_user(10, "点赞者", None, "web.actions.like.user")
        base.enrich_all_users()

        # 没有 Cookie：不请求组织内 profile，只做 3 个公开补全接口
        self.assertEqual(len(calls), 6)
        self.assertEqual(len(base.capabilities), 4)
        for cap in base.capabilities[:3]:
            self.assertTrue(cap["ok"], cap)
            self.assertEqual(cap["http_status"], 200)
            self.assertEqual(cap["count"], 2)
            self.assertIn("共 2 次", cap["note"])
            self.assertIn("成功 2，失败 0", cap["note"])
        org_cap = base.capabilities[3]
        self.assertEqual(org_cap["label"], core.ORG_PROFILE_LABEL)
        self.assertFalse(org_cap["ok"])
        self.assertEqual(org_cap["message"], "未尝试")
        self.assertIn("Cookie", org_cap["hint"])
        self.assertIn("补全 2 位用户", progress[0])
        self.assertIn("补全用户资料 2/2", progress[-1])
        self.assertEqual(base.users[9]["enrich"]["profile"]["data"]["department"], "设计部")

        users = {u["id"]: u for u in base.finalize_users()}
        self.assertEqual(users[9]["department"], "设计部")
        self.assertEqual(users[9]["departments"], ["设计部"])
        self.assertEqual(users[9]["department_status"], "known")
        self.assertEqual(users[9]["department_source"], "web.profile.department")
        self.assertEqual(users[9]["location"], "上海")
        self.assertEqual(users[9]["job_title"], "设计师")
        # 公开 profile 返回 null 但没有 Cookie 时，组织内部门未知（不能断言未填写）
        self.assertEqual(users[10]["department_status"], "unknown")
        self.assertEqual(users[10]["department"], None)
        self.assertIn("需配置登录 Cookie", users[10]["department_note"])

    def test_enrich_with_cookie_fetches_org_profile_and_departments(self) -> None:
        calls = []

        class CookieClient:
            def __init__(self) -> None:
                self.cookie = FAKE_COOKIE
                self.token = FAKE_TOKEN

            def get_json(self, path, params=None, *, label="", auth=True):
                calls.append((path, auth))
                if path.startswith("https://org.example.yuque.com/api/users/"):
                    if "/users/9/" in path:
                        return {"data": {
                            "departments": ["北大附中", "北大附中-教师-高中部", "北大附中-教师-高中部"],
                            "department": "北大附中", "job_title": "教师", "location": "高中部",
                            "orgName": "组织内 Alice", "role": 1, "status": 1,
                            "isPublicUser": False, "description": "组织内简介",
                        }}
                    return {"data": {"departments": [], "department": None, "orgName": "组织内 Bob", "isPublicUser": False}}
                if path.endswith("/profile"):
                    return {"data": {"department": None, "job_title": "", "location": "公开地点", "following_count": 1, "followers_count": 2}}
                if path.endswith("/organizations"):
                    return {"data": [{"name": "Org"}]}
                if path.endswith("/groups"):
                    return {"data": []}
                raise AssertionError("未预期的路径：" + path)

        progress = []
        base = core.InspectorBase(
            self.ref, CookieClient(), enrich_users=True, enrich_workers=1, progress=progress.append,
        )
        base.org_host = "https://org.example.yuque.com"
        base.register_unknown_user(9, "评论者", None, "web.comment.user")
        base.register_unknown_user(10, "点赞者", None, "web.actions.like.user")
        base.enrich_all_users()

        self.assertEqual(len(calls), 8)
        org_calls = [c for c in calls if c[0].startswith("https://org.example.yuque.com/")]
        self.assertEqual(len(org_calls), 2)
        # 组织内 profile 只带 Cookie，不带 X-Auth-Token
        self.assertTrue(all(auth is False for _p, auth in org_calls))
        self.assertIn(("https://org.example.yuque.com/api/users/9/profile", False), calls)
        self.assertEqual(len(base.capabilities), 4)
        for cap in base.capabilities:
            self.assertTrue(cap["ok"], cap)
            self.assertEqual(cap["count"], 2)
        org_cap = base.capabilities[3]
        self.assertEqual(org_cap["label"], core.ORG_PROFILE_LABEL)
        self.assertEqual(org_cap["path"], "https://org.example.yuque.com/api/users/{uid}/profile")
        self.assertIn("需登录 Cookie", org_cap["note"])
        self.assertIn("成功 2，失败 0", org_cap["note"])
        self.assertIsNone(org_cap["hint"])
        self.assertIn("组织内", progress[0])
        self.assertIn("补全用户资料 2/2", progress[-1])

        users = {u["id"]: u for u in base.finalize_users()}
        u9 = users[9]
        self.assertEqual(u9["departments"], ["北大附中", "北大附中-教师-高中部"])
        self.assertEqual(u9["departments_display"], ["北大附中", "北大附中 - 教师 - 高中部"])
        self.assertEqual(u9["department"], "北大附中")
        self.assertEqual(u9["department_status"], "known")
        self.assertEqual(u9["department_source"], "web.org_profile.departments")
        self.assertEqual(u9["job_title"], "教师")
        self.assertEqual(u9["location"], "高中部")
        self.assertEqual(u9["description"], "组织内简介")
        self.assertEqual(u9["org_name"], "组织内 Alice")
        self.assertEqual(u9["following_count"], 1)
        self.assertEqual((u9["followers_count"]), 2)
        self.assertIn("web.org_profile", u9["sources"])
        self.assertEqual(u9["field_sources"]["departments"], "web.org_profile.departments")
        u10 = users[10]
        self.assertEqual(u10["department_status"], "not_filled")
        self.assertEqual(u10["departments"], [])
        self.assertIn("departments 为空", u10["department_note"])
        self.assertEqual(u10["org_name"], "组织内 Bob")
        self.assertEqual(u10["job_title"], "")

    def test_org_profile_skipped_when_host_not_yuque(self) -> None:
        class CookieClient:
            def __init__(self) -> None:
                self.cookie = FAKE_COOKIE
                self.calls = []

            def get_json(self, path, params=None, *, label="", auth=True):
                self.calls.append(path)
                if path.endswith("/profile"):
                    return {"data": {"department": None}}
                return {"data": []}

        client = CookieClient()
        base = core.InspectorBase(self.ref, client, enrich_users=True, enrich_workers=1)
        base.org_host = "https://evil.example.com"  # 非语雀域名：绝不能把 Cookie 发过去
        base.register_unknown_user(11, "读者")
        base.enrich_all_users()
        self.assertEqual(len(client.calls), 3)
        self.assertFalse(any("evil.example.com" in p for p in client.calls))
        org_cap = base.capabilities[3]
        self.assertFalse(org_cap["ok"])
        self.assertEqual(org_cap["message"], "未尝试")
        self.assertIn("未能从公开页面确定组织站点域名", org_cap["note"])
        self.assertTrue(org_cap["hint"])
        u = base.finalize_users()[0]
        self.assertEqual(u["department_status"], "unknown")
        self.assertIn("需配置登录 Cookie", u["department_note"])

    def test_enrich_all_users_failure_records_capability_and_errors(self) -> None:
        class FailingClient:
            def __init__(self) -> None:
                self.calls = 0

            def get_json(self, path, params=None, *, label="", auth=True):
                self.calls += 1
                raise core.HttpError(401, "Unauthorized", path)

        client = FailingClient()
        base = core.InspectorBase(self.ref, client, enrich_users=True, enrich_workers=1)
        base.register_unknown_user(7, "读者", None, "readers.pv_list.user")
        base.enrich_all_users()

        self.assertEqual(client.calls, 3)
        self.assertEqual(len(base.capabilities), 4)
        for cap in base.capabilities[:3]:
            self.assertFalse(cap["ok"])
            self.assertEqual(cap["http_status"], 401)
            self.assertEqual(cap["message"], "Unauthorized")
            self.assertTrue(cap["hint"])
        self.assertEqual(base.capabilities[3]["message"], "未尝试")
        u = base.finalize_users()[0]
        self.assertEqual(u["department_status"], "unknown")
        self.assertIn("查询失败：Unauthorized", u["department_note"])
        self.assertEqual(set(u["enrichment_errors"].keys()), {"profile", "organizations", "groups"})

    def test_enrich_disabled_marks_capabilities_not_executed(self) -> None:
        base = core.InspectorBase(self.ref, core.HttpClient(delay=0), enrich_users=False, enrich_workers=1)
        base.register_unknown_user(8, "读者")
        base.enrich_all_users()
        self.assertEqual(len(base.capabilities), 4)
        self.assertTrue(all(c["message"] == "未执行" for c in base.capabilities))
        self.assertEqual(base.capabilities[3]["label"], core.ORG_PROFILE_LABEL)
        u = base.finalize_users()[0]
        self.assertEqual(u["department_status"], "unknown")
        self.assertIn("未查询用户资料", u["department_note"])


# ---------------------------------------------------------------------------
# 读者阅读时间线（pv_list / uv_list / context_users）
# ---------------------------------------------------------------------------

class TestReaderTimeline(unittest.TestCase):
    def setUp(self) -> None:
        self.ref = core.parse_article_url(SAMPLE_URL)

    @staticmethod
    def _u(uid: int, login: str, name: str) -> dict:
        return {"id": uid, "type": "User", "login": login, "name": name, "status": 1}

    def _client(self, pv_total: int = 12):
        u101 = self._u(101, "alice", "Alice")
        u102 = self._u(102, "bob", "Bob")
        u103 = self._u(103, "carol", "Carol")
        u104 = self._u(104, "dave", "Dave")
        u105 = self._u(105, "eve", "Eve")
        calls = []

        class Client:
            token = FAKE_TOKEN
            cookie = None

            def get_json(self, path, params=None, *, label="", auth=True):
                calls.append((path, dict(params or {})))
                if path.endswith("/pv_list"):
                    return {"data": {"pv": pv_total, "recentVisitHistory": [
                        # 故意打乱顺序，验证按阅读时间倒序排序
                        {"user_id": 101, "updated_at": "2026-01-02T03:00:00.000Z", "user": u101},
                        {"user_id": 102, "updated_at": "2026-01-01T10:00:00.000Z", "user": u102},
                        {"user_id": 101, "updated_at": "2026-01-02T05:30:00.000Z", "user": u101},
                        {"user_id": 103, "updated_at": "2025-12-31T23:59:59.000Z", "user": u103},
                        {"user_id": 101, "updated_at": "2026-01-01T00:00:00.000Z", "user": u101},
                    ]}}
                if path.endswith("/uv_list"):
                    return {"data": {"uv": 4, "recentVisitors": [
                        {"user_id": 101, "updated_at": "2026-01-02T05:30:00.000Z", "user": u101},
                        {"user_id": 102, "updated_at": "2026-01-01T10:00:00.000Z", "user": u102},
                        {"user_id": 104, "updated_at": "2025-12-20T08:00:00.000Z", "user": u104},
                    ]}}
                if path.endswith("/context_users"):
                    return {"data": [u105]}
                raise AssertionError("未预期的路径：" + path)

        return Client(), calls

    def test_collect_readers_sorts_visits_and_builds_visitors(self) -> None:
        client, calls = self._client(pv_total=12)
        base = core.Inspector(self.ref, client, readers_mode="auto", enrich_workers=1)
        res = base._collect_readers(999, 888)

        self.assertTrue(res["attempted"])
        # 三个读者接口并发抓取：调用顺序不固定，但结果与能力列表顺序保持确定
        self.assertCountEqual([c[0] for c in calls], [
            "/api/docs/999/pv_list", "/api/docs/999/uv_list", "/api/docs/999/context_users",
        ])
        self.assertEqual(len(calls), 3)
        self.assertTrue(all(c[1] == {"book_id": 888} for c in calls))

        # 阅读时间线：严格按时间倒序（最新在前），共 5 条
        visits = res["visits"]
        self.assertEqual([v["read_at"] for v in visits], [
            "2026-01-02T05:30:00.000Z",
            "2026-01-02T03:00:00.000Z",
            "2026-01-01T10:00:00.000Z",
            "2026-01-01T00:00:00.000Z",
            "2025-12-31T23:59:59.000Z",
        ])
        self.assertEqual([v["user_id"] for v in visits], [101, 101, 102, 101, 103])
        self.assertEqual(visits[0]["read_at_beijing"], "2026-01-02 13:30:00")
        self.assertEqual(visits[0]["name"], "Alice")
        self.assertEqual(visits[0]["source"], "pv_list")

        # 按读者汇总：4 位（含只在 uv_list 出现的 Dave），按最近阅读倒序
        visitors = res["visitors"]
        self.assertEqual([v["user_id"] for v in visitors], [101, 102, 103, 104])
        v101, v102, v103, v104 = visitors
        self.assertEqual((v101["visit_count"], v101["in_pv_list"], v101["in_uv_list"]), (3, True, True))
        self.assertEqual(v101["first_read_at"], "2026-01-01T00:00:00.000Z")
        self.assertEqual(v101["last_read_at"], "2026-01-02T05:30:00.000Z")
        self.assertEqual(v101["last_read_source"], "pv_list")
        self.assertEqual((v102["visit_count"], v102["first_read_at"]), (1, "2026-01-01T10:00:00.000Z"))
        self.assertEqual((v103["visit_count"], v103["in_pv_list"], v103["in_uv_list"]), (1, True, False))
        self.assertEqual((v104["visit_count"], v104["first_read_at"]), (0, None))
        self.assertFalse(v104["in_pv_list"])
        self.assertEqual(v104["last_read_source"], "uv_list")
        self.assertEqual(v104["last_read_at"], "2025-12-20T08:00:00.000Z")

        summary = res["summary"]
        self.assertEqual((summary["pv"], summary["uv"]), (12, 4))
        self.assertEqual((summary["visit_records"], summary["visitor_count"]), (5, 4))
        self.assertTrue(summary["pv_records_truncated"])
        self.assertEqual((summary["visitors_in_pv"], summary["visitors_only_in_uv"]), (3, 1))
        self.assertEqual(summary["first_read_at"], "2025-12-31T23:59:59.000Z")
        self.assertEqual(summary["last_read_at"], "2026-01-02T05:30:00.000Z")

        # 端点原始数据仍完整保留
        self.assertEqual(res["endpoints"]["pv_list"]["raw"]["pv"], 12)
        self.assertEqual(res["endpoints"]["uv_list"]["raw"]["uv"], 4)
        self.assertEqual(res["endpoints"]["context_users"]["ok"], True)

        # 读者角色与详情：101 一条（3 次）、104 来自 uv_list、105 仅 context_users
        inv101 = [i for i in base.users[101]["involvements"] if i["role"] == "读者"]
        self.assertEqual(len(inv101), 1)
        self.assertIn("3 次", inv101[0]["detail"])
        self.assertIn("2026-01-02 13:30:00", inv101[0]["detail"])
        self.assertEqual(inv101[0]["source"], "readers.pv_list")
        inv104 = [i for i in base.users[104]["involvements"] if i["role"] == "读者"]
        self.assertEqual(len(inv104), 1)
        self.assertIn("uv_list", inv104[0]["detail"])
        self.assertEqual(inv104[0]["source"], "readers.uv_list")
        inv105 = [i for i in base.users[105]["involvements"] if i["role"] == "读者"]
        self.assertEqual(len(inv105), 1)
        self.assertIn("context_users", inv105[0]["detail"])
        self.assertNotIn("visits", base.users[101])

        # finalize_users：把最近阅读 / 可见记录次数写入用户档案
        users = {u["id"]: u for u in base.finalize_users()}
        self.assertEqual(users[101]["last_read_at"], "2026-01-02T05:30:00.000Z")
        self.assertEqual(users[101]["first_read_at"], "2026-01-01T00:00:00.000Z")
        self.assertEqual(users[101]["visit_count"], 3)
        self.assertEqual(users[101]["last_read_source"], "pv_list")
        self.assertEqual(users[104]["visit_count"], 0)
        self.assertIsNone(users[104]["first_read_at"])
        self.assertEqual(users[104]["last_read_source"], "uv_list")
        self.assertIsNone(users[105]["last_read_at"])
        self.assertIsNone(users[105]["visit_count"])
        self.assertIn("readers.uv_list.user", users[104]["sources"])

    def test_collect_readers_complete_when_no_truncation(self) -> None:
        client, _calls = self._client(pv_total=5)
        base = core.Inspector(self.ref, client, readers_mode="auto", enrich_workers=1)
        res = base._collect_readers(999, 888)
        self.assertFalse(res["summary"]["pv_records_truncated"])
        self.assertEqual(res["summary"]["pv"], 5)

    def test_collect_readers_unavailable_without_credentials(self) -> None:
        class NoAuthClient:
            token = None
            cookie = None

            def get_json(self, *args, **kwargs):
                raise AssertionError("没有凭据时不应发起请求")

        base = core.Inspector(self.ref, NoAuthClient(), readers_mode="auto")
        res = base._collect_readers(999, 888)
        self.assertFalse(res["attempted"])
        self.assertEqual(res["visits"], [])
        self.assertEqual(res["visitors"], [])
        self.assertEqual(res["summary"]["visit_records"], 0)
        self.assertEqual(res["summary"]["visitor_count"], 0)
        self.assertEqual(res["summary"]["visitors_in_pv"], 0)
        self.assertEqual(res["summary"]["visitors_only_in_uv"], 0)
        self.assertFalse(res["summary"]["pv_records_truncated"])
        self.assertEqual(base._reader_stats, {})


# ---------------------------------------------------------------------------
# 多线程并发抓取（相互独立的只读 GET）
# ---------------------------------------------------------------------------

class TestThreadedFetch(unittest.TestCase):
    def setUp(self) -> None:
        self.ref = core.parse_article_url(SAMPLE_URL)

    def test_reader_endpoints_run_in_parallel_and_keep_capability_order(self) -> None:
        barrier = threading.Barrier(3, timeout=5)
        calls = []
        lock = threading.Lock()

        class ParallelClient:
            token = FAKE_TOKEN
            cookie = None

            def get_json(self, path, params=None, *, label="", auth=True):
                with lock:
                    calls.append(path)
                # 若三个接口是串行执行，等待 3 方会超时失败；并发执行则同时到达并放行
                barrier.wait()
                if path.endswith("/pv_list"):
                    return {"data": {"pv": 1, "recentVisitHistory": [
                        {"user_id": 1, "updated_at": "2026-01-01T00:00:00.000Z", "user": {"id": 1, "login": "a", "name": "A"}},
                    ]}}
                if path.endswith("/uv_list"):
                    return {"data": {"uv": 1, "recentVisitors": []}}
                if path.endswith("/context_users"):
                    return {"data": []}
                raise AssertionError("未预期的路径：" + path)

        base = core.Inspector(self.ref, ParallelClient(), readers_mode="on", workers=3)
        res = base._collect_readers(1, 2)
        self.assertTrue(res["attempted"])
        self.assertEqual(res["summary"]["visit_records"], 1)
        self.assertEqual(len(calls), 3)
        self.assertEqual([cap["path"] for cap in base.capabilities], [
            "/api/docs/1/pv_list", "/api/docs/1/uv_list", "/api/docs/1/context_users",
        ])

    def test_version_details_run_in_parallel_and_keep_order(self) -> None:
        barrier = threading.Barrier(4, timeout=5)
        versions = [
            {"id": i, "doc_id": 1, "slug": f"v{i}", "title": f"版本 {i}", "user_id": 1,
             "created_at": f"2026-01-0{i}T00:00:00.000Z"}
            for i in range(1, 5)
        ]

        class ParallelClient:
            token = FAKE_TOKEN
            cookie = None

            def get_json(self, path, params=None, *, label="", auth=True):
                if path == "/api/v2/doc_versions":
                    return {"data": versions}
                if path.startswith("/api/v2/doc_versions/"):
                    vid = int(path.rsplit("/", 1)[1])
                    barrier.wait()
                    # 故意让较小 ID 更晚返回，验证输出仍按版本列表顺序
                    time.sleep(0.01 * (5 - vid))
                    return {"data": {"id": vid, "title": f"版本 {vid}", "user_id": 1}}
                raise AssertionError("未预期的路径：" + path)

        base = core.Inspector(
            self.ref, ParallelClient(), readers_mode="off", enrich_workers=1, workers=4,
            version_detail_count=4,
        )
        res = base._collect_versions(1)
        self.assertTrue(res["ok"])
        self.assertEqual([d["id"] for d in res["details"]], [1, 2, 3, 4])
        self.assertEqual([cap["label"] for cap in base.capabilities], [
            "官方 v2 · 历史版本列表",
            "官方 v2 · 历史版本详情 #1",
            "官方 v2 · 历史版本详情 #2",
            "官方 v2 · 历史版本详情 #3",
            "官方 v2 · 历史版本详情 #4",
        ])

    def test_group_stats_run_in_parallel(self) -> None:
        barrier = threading.Barrier(4, timeout=5)

        class ParallelClient:
            token = FAKE_TOKEN
            cookie = None

            def get_json(self, path, params=None, *, label="", auth=True):
                if "/api/v2/groups/" in path and "/statistics" in path:
                    barrier.wait()
                    return {"data": {"path": path}}
                raise AssertionError("未预期的路径：" + path)

        base = core.Inspector(self.ref, ParallelClient(), group_stats=True, workers=4)
        stats, members = base._collect_group_extras()
        self.assertIsNone(members)
        self.assertEqual(list(stats.keys()), ["statistics", "statistics/members", "statistics/books", "statistics/docs"])
        self.assertTrue(all(item["ok"] for item in stats.values()))
        self.assertEqual(len(base.capabilities), 4)
        self.assertTrue(all(cap["ok"] for cap in base.capabilities))

    def test_run_parallel_collects_report_in_deterministic_order(self) -> None:
        class Client:
            token = FAKE_TOKEN
            cookie = None
            request_log = []
            base_url = core.API_BASE

            def get_text(self, url, *, label="", auth=True):
                raise core.HttpError(404, "需要登录", url)

            def get_json(self, path, params=None, *, label="", auth=True):
                if path == "/api/v2/repos/tqpgmr/helloswx":
                    return {"data": {"name": "知识库", "creator_id": 10}}
                if path == "/api/v2/repos/tqpgmr/helloswx/docs/myxlf":
                    return {"data": {
                        "id": 123, "book_id": 456, "title": "测试文章", "body": "# 正文",
                        "user_id": 10, "user": {"id": 10, "login": "author", "name": "作者"},
                    }}
                if path == "/api/docs/123":
                    return {"data": {"title": "测试文章", "user": {"id": 10, "login": "author", "name": "作者"}}}
                if path == "/api/v2/repos/tqpgmr/helloswx/toc":
                    return {"data": []}
                if path == "/api/docs/123/contributors":
                    return {"data": [{"id": 11, "login": "contributor", "name": "贡献者"}]}
                if path == "/api/v2/doc_versions":
                    return {"data": [{"id": 1, "title": "版本 1", "user_id": 10}]}
                if path == "/api/comments":
                    return {"data": []}
                if path == "/api/actions/users":
                    action = (params or {}).get("action_type")
                    items = [{"id": 20, "login": "fan", "name": "粉丝", "action_created_at": "2026-01-01T00:00:00.000Z"}] if action == "like" else []
                    return {"data": items, "meta": {"hasMore": False}}
                if path == "/api/docs/123/pv_list":
                    return {"data": {"pv": 0, "recentVisitHistory": []}}
                if path == "/api/docs/123/uv_list":
                    return {"data": {"uv": 0, "recentVisitors": []}}
                if path == "/api/docs/123/context_users":
                    return {"data": []}
                raise AssertionError("未预期的路径：" + path)

        base = core.Inspector(
            self.ref, Client(), enrich_users=False, readers_mode="auto",
            include_extra_actions=True, enrich_workers=1, workers=4,
        )
        report = base.run()
        self.assertEqual(report["article"]["title"], "测试文章")
        self.assertEqual(report["article"]["body_markdown"], "# 正文")
        labels = [cap["label"] for cap in report["capabilities"]]
        self.assertEqual(labels[:5], [
            "公开页面 · window.appData（组织/团队/知识库/文档元数据）",
            "官方 v2 · 知识库信息",
            "官方 v2 · 文档详情与正文",
            "Web · 文档详情（含 Lake 内容与作者对象）",
            "官方 v2 · 知识库目录",
        ])
        self.assertLess(labels.index("Web · 贡献者列表"), labels.index("官方 v2 · 历史版本列表"))
        self.assertLess(labels.index("Web · 读者明细 pv_list"), labels.index("Web · 读者明细 uv_list"))
        self.assertLess(labels.index("Web · 读者明细 uv_list"), labels.index("Web · 读者明细 context_users"))
        users = {u["id"]: u for u in report["users"]}
        self.assertIn(10, users)
        self.assertIn(11, users)
        self.assertIn(20, users)
        self.assertEqual(report["interactions"]["likes"]["fetched_count"], 1)
        self.assertFalse(report["meta"]["cookie_configured"])

    def test_enrich_users_runs_in_parallel_with_deterministic_capabilities(self) -> None:
        barrier = threading.Barrier(4, timeout=5)

        class ParallelEnrichClient:
            token = FAKE_TOKEN
            cookie = None

            def get_json(self, path, params=None, *, label="", auth=True):
                if path.endswith("/profile"):
                    barrier.wait()
                    uid = int(path.split("/users/")[1].split("/")[0])
                    return {"data": {"department": f"D{uid}"}}
                if path.endswith("/organizations"):
                    return {"data": []}
                if path.endswith("/groups"):
                    return {"data": []}
                raise AssertionError("未预期的路径：" + path)

        base = core.InspectorBase(
            self.ref, ParallelEnrichClient(), enrich_users=True, enrich_workers=4,
        )
        for uid in (1, 2, 3, 4):
            base.register_unknown_user(uid, "读者")
        base.enrich_all_users()
        self.assertEqual(len(base.capabilities), 4)
        self.assertEqual([c["label"] for c in base.capabilities[:3]], [x[2] for x in core.ENRICH_ENDPOINTS])
        for cap in base.capabilities[:3]:
            self.assertTrue(cap["ok"], cap)
            self.assertEqual(cap["count"], 4)
        users = {u["id"]: u for u in base.finalize_users()}
        for uid in (1, 2, 3, 4):
            self.assertEqual(users[uid]["department"], f"D{uid}")

    def test_deadline_skips_remaining_enrichment_without_errors(self) -> None:
        class NoNetworkClient:
            token = FAKE_TOKEN
            cookie = None

            def __init__(self) -> None:
                self.calls = 0

            def get_json(self, *args, **kwargs):
                self.calls += 1
                raise AssertionError("超过时间预算后不应再发请求")

        ref = core.parse_article_url(SAMPLE_URL)
        client = NoNetworkClient()
        base = core.Inspector(
            ref, client, enrich_users=True, enrich_workers=2,
            deadline=time.monotonic() - 1,
        )
        base.register_user({"id": 1, "login": "alice", "name": "Alice"}, "web.comment.user", "评论者")
        base.enrich_all_users()
        self.assertEqual(client.calls, 0)
        self.assertTrue(base.users[1]["enrich"]["profile"]["skipped"])
        self.assertTrue(base.users[1]["enrich"]["organizations"]["skipped"])
        self.assertTrue(base.users[1]["enrich"]["groups"]["skipped"])
        cap = next(c for c in base.capabilities if c["label"] == core.ENRICH_ENDPOINTS[0][2])
        self.assertFalse(cap["ok"])
        self.assertIn("时间预算", cap["note"])
        self.assertIn("时间上限", cap["message"])

    def test_run_inspect_passes_time_budget_deadline(self) -> None:
        captured = {}

        class FakeInspector:
            def __init__(self, ref, client, **kwargs):
                captured["kwargs"] = kwargs
                captured["client_deadline"] = client.deadline
                captured["client_delay"] = client.delay

            def run(self):
                return make_report()

        events = []
        t0 = time.monotonic()
        with mock.patch.object(core, "Inspector", FakeInspector):
            core.run_inspect({"url": SAMPLE_URL}, events.append, time_budget=10)
        self.assertEqual([e["type"] for e in events], ["start", "result"])
        deadline = captured["kwargs"]["deadline"]
        self.assertIsNotNone(deadline)
        self.assertGreaterEqual(deadline, t0 + 9)
        self.assertLessEqual(deadline, time.monotonic() + 10.5)
        self.assertEqual(captured["client_deadline"], deadline)
        self.assertEqual(captured["client_delay"], core.DEFAULT_REQUEST_DELAY)
        self.assertEqual(captured["kwargs"]["enrich_workers"], core.DEFAULT_ENRICH_WORKERS)
        self.assertGreaterEqual(core.DEFAULT_ENRICH_WORKERS, 16)
        self.assertLessEqual(core.DEFAULT_REQUEST_DELAY, 0.02)


# ---------------------------------------------------------------------------
# Markdown 报告
# ---------------------------------------------------------------------------

class TestMarkdownReport(unittest.TestCase):
    def test_render_markdown_sections_and_truthful_departments(self) -> None:
        report = make_report()
        report["meta"]["token_configured"] = True
        os_token = os.environ.get(core.TOKEN_ENV)
        os.environ[core.TOKEN_ENV] = FAKE_TOKEN
        try:
            md = core.render_markdown(report, article_filename="team_book_doc.article.md")
        finally:
            if os_token is None:
                os.environ.pop(core.TOKEN_ENV, None)
            else:
                os.environ[core.TOKEN_ENV] = os_token

        self.assertIn("# 语雀文章只读分析报告：测试文章", md)
        self.assertIn("Token 已配置", md)
        self.assertIn("Cookie 未配置", md)
        self.assertIn("共 2 位。部门信息：1 位已知，1 位未填写，0 位未知。", md)
        self.assertIn("部门分布（同一人可属于多个部门）：示例组织（1 位）；示例组织 - 研发部（1 位）", md)
        self.assertIn("| 1 | Alice | `alice` | 101 | 示例组织；示例组织 - 研发部 | 北京 |", md)
        self.assertIn("| 2 | Bob | `bob` | 102 | 未填写 |", md)
        self.assertIn("- 部门：\n  - 示例组织\n  - 示例组织 - 研发部", md)
        self.assertIn("- 组织内名称：Alice（组织）", md)
        self.assertIn("- 部门：未填写（组织内资料返回的 departments 为空（用户未填写部门或未加入部门））", md)
        self.assertIn("组织内用户资料 profile", md)
        self.assertIn("失败（HTTP 401）", md)
        self.assertIn("未尝试", md)
        self.assertIn("很有帮助", md)
        self.assertIn("team_book_doc.article.md", md)
        self.assertNotIn(FAKE_TOKEN, md)
        # 凭据内容不应出现在报告里（包括假 Cookie）
        self.assertNotIn(FAKE_COOKIE, md)

    def test_render_markdown_without_token_shows_unconfigured(self) -> None:
        report = make_report()
        report["meta"]["token_configured"] = False
        md = core.render_markdown(report)
        self.assertIn("Token 未配置", md)
        self.assertNotIn("Traceback", md)

    def test_render_markdown_reader_timeline_and_summary(self) -> None:
        report = make_report()
        report["interactions"]["readers"] = {
            "attempted": True,
            "summary": {
                "pv": 12, "uv": 3, "visit_records": 3, "visitor_count": 3,
                "visitors_in_pv": 2, "visitors_only_in_uv": 1, "pv_records_truncated": True,
                "first_read_at": "2026-01-01T00:00:00Z", "last_read_at": "2026-01-02T05:30:00Z",
            },
            "visits": [
                {"user_id": 101, "name": "Alice", "login": "alice", "read_at": "2026-01-02T05:30:00Z", "read_at_beijing": "2026-01-02 13:30:00", "source": "pv_list"},
                {"user_id": 101, "name": "Alice", "login": "alice", "read_at": "2026-01-01T12:00:00Z", "read_at_beijing": "2026-01-01 20:00:00", "source": "pv_list"},
                {"user_id": 102, "name": "Bob", "login": "bob", "read_at": "2026-01-01T00:00:00Z", "read_at_beijing": "2026-01-01 08:00:00", "source": "pv_list"},
            ],
            "visitors": [
                {"user_id": 101, "name": "Alice", "login": "alice", "visit_count": 2, "first_read_at": "2026-01-01T12:00:00Z", "last_read_at": "2026-01-02T05:30:00Z", "last_read_source": "pv_list", "in_pv_list": True, "in_uv_list": True},
                {"user_id": 102, "name": "Bob", "login": "bob", "visit_count": 1, "first_read_at": "2026-01-01T00:00:00Z", "last_read_at": "2026-01-01T00:00:00Z", "last_read_source": "pv_list", "in_pv_list": True, "in_uv_list": True},
                {"user_id": 103, "name": "Carol", "login": "carol", "visit_count": 0, "first_read_at": None, "last_read_at": "2025-12-20T08:00:00Z", "last_read_source": "uv_list", "in_pv_list": False, "in_uv_list": True},
            ],
            "endpoints": {
                "pv_list": {"ok": True, "status": 200, "extracted_users": 2, "raw": {}},
                "uv_list": {"ok": True, "status": 200, "extracted_users": 3, "raw": {}},
                "context_users": {"ok": False, "status": 401, "message": "Unauthorized", "hint": "需要 Cookie"},
            },
            "extracted_users": [],
        }
        carol = make_user_101()
        carol.update({"id": 103, "login": "carol", "name": "Carol", "display_name": "Carol", "roles": ["读者"]})
        report["users"].append(carol)
        md = core.render_markdown(report)
        self.assertIn("### 读者阅读时间线（按时间倒序，最新在前；共 3 条）", md)
        self.assertIn("更早的 9 次访问未包含在接口响应中", md)
        self.assertIn("| 1 | 2026-01-02 13:30:00 | Alice | `alice` | 101 |", md)
        self.assertIn("| 2 | 2026-01-01 20:00:00 | Alice | `alice` | 101 |", md)
        self.assertIn("| 3 | 2026-01-01 08:00:00 | Bob | `bob` | 102 |", md)
        self.assertLess(md.index("### 读者阅读时间线"), md.index("### 按读者汇总"))
        self.assertIn("| 3 | Carol | `carol` | 103 | —（仅 uv_list） | — | 2025-12-20 16:00:00 | uv_list（仅最近访客） |", md)
        self.assertIn("pv_list 成功（最近 3 条记录 / 总阅读 12）", md)
        self.assertIn("uv_list 成功（3 位读者 / 总访客 3）", md)
        # 阅读时间线必须按时间倒序：13:30 → 20:00（前一日）→ 08:00（前一日）
        tl = md[md.index("### 读者阅读时间线"):md.index("### 按读者汇总")]
        self.assertLess(tl.index("2026-01-02 13:30:00"), tl.index("2026-01-01 20:00:00"))
        self.assertLess(tl.index("2026-01-01 20:00:00"), tl.index("2026-01-01 08:00:00"))
        # 9.3 按读者列出每一次可见访问（Alice 两次；Carol 只有 uv_list 最近访问）
        self.assertIn("### 按读者：每次可见访问时间（最新在前）", md)
        self.assertIn("- **Alice**（`alice`，ID 101）— 2 次：2026-01-02 13:30:00、2026-01-01 20:00:00", md)
        self.assertIn("- **Carol**（`carol`，ID 103）— pv_list 可见记录中无访问；仅 uv_list 最近访问：2025-12-20 16:00:00", md)
        self.assertIn("更早的访问记录 API 未提供", md)
        self.assertNotIn(FAKE_TOKEN, md)

    def test_build_article_markdown(self) -> None:
        report = make_report()
        md = core.build_article_markdown(report)
        self.assertTrue(md.startswith("# 测试文章"))
        self.assertIn(SAMPLE_URL, md)
        self.assertIn("这是**测试**正文。", md)
        self.assertNotIn(FAKE_TOKEN, md)


# ---------------------------------------------------------------------------
# 本地 Web 服务
# ---------------------------------------------------------------------------

SERVER_LOG_LINES: list = []


class RecordingHandler(web_server.Handler):
    """沿用真实 Handler，只把访问日志收集到列表里供断言，不打印到终端。"""

    def log_message(self, fmt: str, *args: object) -> None:
        SERVER_LOG_LINES.append(fmt % args)


class TestWebServer(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.httpd = web_server.LocalServer(("127.0.0.1", 0), RecordingHandler)
        cls.port = cls.httpd.server_address[1]
        cls.base = f"http://127.0.0.1:{cls.port}"
        cls.thread = threading.Thread(target=cls.httpd.serve_forever, daemon=True)
        cls.thread.start()
        # 绕过系统代理，直接访问本机回环地址
        cls.opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    @classmethod
    def tearDownClass(cls) -> None:
        cls.httpd.shutdown()
        cls.httpd.server_close()
        cls.thread.join(timeout=5)

    def setUp(self) -> None:
        SERVER_LOG_LINES.clear()

    def _get(self, path: str, timeout: float = 10):
        return self.opener.open(self.base + path, timeout=timeout)

    def _post_json(self, payload: dict) -> urllib.request.Request:
        return urllib.request.Request(
            self.base + "/api/inspect",
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )

    def test_index_and_static_assets(self) -> None:
        with self._get("/") as resp:
            self.assertEqual(resp.status, 200)
            self.assertEqual(resp.headers.get_content_type(), "text/html")
            csp = resp.headers.get("Content-Security-Policy", "")
            self.assertIn("default-src 'self'", csp)
            self.assertIn("frame-ancestors 'none'", csp)
            html = resp.read().decode("utf-8")
        self.assertIn('id="fetch-form"', html)
        self.assertIn('id="tab-panels"', html)
        self.assertIn('id="history-panel"', html)
        self.assertIn('id="history-list"', html)
        self.assertIn('id="cred-storage-select"', html)
        self.assertIn("/static/app.js", html)

        with self._get("/static/style.css") as resp:
            self.assertEqual(resp.status, 200)
            self.assertEqual(resp.headers.get_content_type(), "text/css")
            self.assertEqual(resp.headers.get("Cache-Control"), "no-store")
            css = resp.read().decode("utf-8")
        self.assertIn("--accent", css)

        with self._get("/static/app.js") as resp:
            self.assertEqual(resp.status, 200)
            self.assertIn("javascript", resp.headers.get_content_type())
            self.assertEqual(resp.headers.get("Cache-Control"), "no-store")
            js = resp.read().decode("utf-8")
        self.assertIn("sanitizeHtml", js)
        self.assertIn("yuque.viewer.history.v1", js)
        self.assertIn("sessionStorage", js)
        self.assertIn("saveHistoryRecord", js)
        self.assertNotIn(FAKE_TOKEN, js)

    def test_favicon_returns_204(self) -> None:
        with self._get("/favicon.ico") as resp:
            self.assertEqual(resp.status, 204)
            self.assertEqual(resp.read(), b"")

    def test_unknown_get_returns_404_json(self) -> None:
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            self._get("/no-such-page")
        err = ctx.exception
        self.assertEqual(err.code, 404)
        body = json.loads(err.read().decode("utf-8"))
        err.close()
        self.assertEqual(body["error"], "Not Found")
        self.assertTrue(any("GET /no-such-page" in line for line in SERVER_LOG_LINES))

    def test_post_invalid_json_returns_400(self) -> None:
        req = urllib.request.Request(
            self.base + "/api/inspect", data=b"{not json",
            headers={"Content-Type": "application/json"}, method="POST",
        )
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            self.opener.open(req, timeout=10)
        err = ctx.exception
        self.assertEqual(err.code, 400)
        body = json.loads(err.read().decode("utf-8"))
        err.close()
        self.assertIn("请求解析失败", body["error"])
        self.assertTrue(any("POST /api/inspect" in line and "400" in line for line in SERVER_LOG_LINES))

    def test_inspect_invalid_url_streams_error_without_leaking_credentials(self) -> None:
        payload = {"url": "https://example.com/a/b/c", "token": FAKE_TOKEN, "cookie": FAKE_COOKIE}
        with self.opener.open(self._post_json(payload), timeout=10) as resp:
            self.assertEqual(resp.status, 200)
            self.assertEqual(resp.headers.get_content_type(), "application/x-ndjson")
            raw = resp.read().decode("utf-8")
        events = [json.loads(line) for line in raw.splitlines() if line.strip()]
        self.assertEqual([e["type"] for e in events], ["error"])
        self.assertIn("仅支持 *.yuque.com", events[0]["message"])
        self.assertNotIn(FAKE_TOKEN, raw)
        self.assertNotIn(FAKE_COOKIE, raw)
        # 服务端访问日志只留方法/路径/状态，不含请求体里的 Token 与 Cookie
        log_text = "\n".join(SERVER_LOG_LINES)
        self.assertIn("POST /api/inspect", log_text)
        self.assertIn("200", log_text)
        self.assertNotIn(FAKE_TOKEN, log_text)
        self.assertNotIn(FAKE_COOKIE, log_text)

    def test_inspect_success_streams_progress_and_result(self) -> None:
        captured = {}

        class FakeInspector:
            def __init__(self, ref, client, **kwargs):
                captured["ref"] = ref
                captured["token"] = client.token
                captured["cookie"] = client.cookie
                captured["kwargs"] = kwargs
                captured["progress"] = kwargs.get("progress")

            def run(self):
                if captured["progress"]:
                    captured["progress"]("模拟进度：补全用户资料 2/2 …")
                return make_report()

        payload = {
            "url": SAMPLE_URL,
            "token": FAKE_TOKEN,
            "cookie": FAKE_COOKIE,
            "enrich_users": True,
            "include_extra_actions": False,
            "group_members": False,
            "group_stats": True,
            "version_detail_count": 999,
            "max_pages": 999,
        }
        with mock.patch.object(web_server.core, "Inspector", FakeInspector):
            with self.opener.open(self._post_json(payload), timeout=10) as resp:
                self.assertEqual(resp.status, 200)
                self.assertEqual(resp.headers.get_content_type(), "application/x-ndjson")
                raw = resp.read().decode("utf-8")

        events = [json.loads(line) for line in raw.splitlines() if line.strip()]
        self.assertEqual([e["type"] for e in events], ["start", "progress", "result"])
        self.assertEqual(events[1]["message"], "模拟进度：补全用户资料 2/2 …")
        result = events[2]
        self.assertEqual(result["file_base"], "tqpgmr_helloswx_myxlf")
        self.assertEqual(result["report"]["article"]["title"], "测试文章")
        self.assertIn("测试文章", result["markdown"])
        self.assertTrue(result["article_markdown"].startswith("# 测试文章"))
        self.assertEqual(captured["ref"].canonical_url, SAMPLE_URL)
        self.assertEqual(captured["token"], FAKE_TOKEN)
        self.assertEqual(captured["cookie"], FAKE_COOKIE)
        self.assertEqual(captured["kwargs"]["version_detail_count"], 20)  # 上限 20
        self.assertEqual(captured["kwargs"]["max_pages"], 20)  # 上限 20
        self.assertTrue(captured["kwargs"]["enrich_users"])
        self.assertFalse(captured["kwargs"]["include_extra_actions"])
        self.assertTrue(captured["kwargs"]["group_stats"])
        self.assertGreaterEqual(captured["kwargs"]["enrich_workers"], 1)
        self.assertGreaterEqual(captured["kwargs"]["workers"], 1)
        self.assertNotIn(FAKE_TOKEN, raw)
        self.assertNotIn(FAKE_COOKIE, raw)
        log_text = "\n".join(SERVER_LOG_LINES)
        self.assertIn("POST /api/inspect", log_text)
        self.assertNotIn(FAKE_TOKEN, log_text)
        self.assertNotIn(FAKE_COOKIE, log_text)


class TestVercelDeployment(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.vercel_cfg = json.loads((ROOT / "vercel.json").read_text(encoding="utf-8"))
        spec = importlib.util.spec_from_file_location("vercel_inspect", ROOT / "api" / "inspect.py")
        cls.mod = importlib.util.module_from_spec(spec)
        assert spec.loader is not None
        spec.loader.exec_module(cls.mod)

    @staticmethod
    def _call(method: str = "POST", body: bytes = b"", content_length=None):
        status_headers = {}

        def start_response(status, headers):
            status_headers["status"] = status
            status_headers["headers"] = dict(headers)

        environ = {
            "REQUEST_METHOD": method,
            "CONTENT_LENGTH": str(len(body) if content_length is None else content_length),
            "wsgi.input": io.BytesIO(body),
        }
        chunks = TestVercelDeployment.mod.app(environ, start_response)
        return status_headers["status"], status_headers["headers"], b"".join(chunks)

    def test_vercel_config_rewrites_static_and_function(self) -> None:
        cfg = self.vercel_cfg
        rewrites = {r["source"]: r["destination"] for r in cfg.get("rewrites", [])}
        self.assertEqual(rewrites["/"], "/web/index.html")
        self.assertEqual(rewrites["/static/app.js"], "/web/app.js")
        self.assertEqual(rewrites["/static/style.css"], "/web/style.css")
        fn = cfg["functions"]["api/inspect.py"]
        self.assertEqual(fn["includeFiles"], "yuque_reader.py")
        self.assertEqual(fn["maxDuration"], 300)
        ignore = (ROOT / ".vercelignore").read_text(encoding="utf-8")
        self.assertIn("out/", ignore)
        self.assertIn(".env", ignore)

    def test_wsgi_rejects_non_post_and_invalid_payload(self) -> None:
        status, headers, body = self._call("GET")
        self.assertTrue(status.startswith("405"))
        self.assertEqual(json.loads(body)["error"], "Method Not Allowed")
        status, headers, body = self._call("POST", b"{bad json")
        self.assertTrue(status.startswith("400"))
        self.assertIn("请求解析失败", json.loads(body)["error"])
        status, headers, body = self._call("POST", b"{}", content_length=2_000_001)
        self.assertTrue(status.startswith("413"))

    def test_wsgi_inspect_returns_ndjson_events_without_leaking_credentials(self) -> None:
        captured = {}

        class FakeInspector:
            def __init__(self, ref, client, **kwargs):
                captured["token"] = client.token
                captured["cookie"] = client.cookie
                captured["progress"] = kwargs.get("progress")

            def run(self):
                if captured["progress"]:
                    captured["progress"]("模拟进度 1/1")
                return make_report()

        payload = {
            "url": SAMPLE_URL,
            "token": FAKE_TOKEN,
            "cookie": FAKE_COOKIE,
            "enrich_users": True,
            "include_extra_actions": False,
            "version_detail_count": 999,
        }
        with mock.patch.object(core, "Inspector", FakeInspector):
            status, headers, body = self._call("POST", json.dumps(payload).encode("utf-8"))
        self.assertTrue(status.startswith("200"))
        self.assertIn("application/x-ndjson", headers["Content-Type"])
        raw = body.decode("utf-8")
        events = [json.loads(line) for line in raw.splitlines() if line.strip()]
        self.assertEqual([e["type"] for e in events], ["start", "progress", "result"])
        self.assertEqual(events[1]["message"], "模拟进度 1/1")
        self.assertEqual(events[2]["file_base"], "tqpgmr_helloswx_myxlf")
        self.assertEqual(events[2]["report"]["article"]["title"], "测试文章")
        self.assertEqual(captured["token"], FAKE_TOKEN)
        self.assertEqual(captured["cookie"], FAKE_COOKIE)
        self.assertNotIn(FAKE_TOKEN, raw)
        self.assertNotIn(FAKE_COOKIE, raw)

    def test_wsgi_invalid_url_emits_error_without_leaking_credentials(self) -> None:
        payload = {"url": "https://example.com/a/b/c", "token": FAKE_TOKEN, "cookie": FAKE_COOKIE}
        status, headers, body = self._call("POST", json.dumps(payload).encode("utf-8"))
        self.assertTrue(status.startswith("200"))
        raw = body.decode("utf-8")
        events = [json.loads(line) for line in raw.splitlines() if line.strip()]
        self.assertEqual([e["type"] for e in events], ["error"])
        self.assertIn("仅支持 *.yuque.com", events[0]["message"])
        self.assertNotIn(FAKE_TOKEN, raw)
        self.assertNotIn(FAKE_COOKIE, raw)

    def test_wsgi_streams_progress_before_crawl_completes(self) -> None:
        gate = threading.Event()
        captured = {}

        class FakeInspector:
            def __init__(self, ref, client, **kwargs):
                captured["deadline"] = kwargs.get("deadline")
                captured["client_deadline"] = client.deadline
                captured["progress"] = kwargs.get("progress")

            def run(self):
                captured["progress"]("实时进度：开始抓取")
                # 模拟耗时抓取：在 gate 释放前不返回结果，验证浏览器此时已能收到进度
                gate.wait(5)
                return make_report()

        payload = {"url": SAMPLE_URL, "token": FAKE_TOKEN, "cookie": FAKE_COOKIE}
        status_headers = {}

        def start_response(status, headers):
            status_headers["status"] = status
            status_headers["headers"] = dict(headers)

        environ = {
            "REQUEST_METHOD": "POST",
            "CONTENT_LENGTH": str(len(json.dumps(payload).encode("utf-8"))),
            "wsgi.input": io.BytesIO(json.dumps(payload).encode("utf-8")),
        }
        try:
            with mock.patch.object(core, "Inspector", FakeInspector):
                chunks = TestVercelDeployment.mod.app(environ, start_response)
                it = iter(chunks)
                first = next(it)
                second = next(it)
                self.assertTrue(status_headers["status"].startswith("200"))
                self.assertNotIn("Content-Length", status_headers["headers"])
                events_so_far = [json.loads(line) for line in (first + second).decode("utf-8").splitlines() if line.strip()]
                self.assertEqual([e["type"] for e in events_so_far], ["start", "progress"])
                self.assertEqual(events_so_far[1]["message"], "实时进度：开始抓取")
                self.assertFalse(gate.is_set())
                # 预算默认应为较长的 280 秒，而不是在测试期间提前截断
                self.assertIsNotNone(captured["deadline"])
                self.assertGreater(captured["deadline"], time.monotonic() + 200)
                self.assertEqual(captured["client_deadline"], captured["deadline"])
                gate.set()
                rest = b"".join(it)
        finally:
            gate.set()
        raw = (first + second + rest).decode("utf-8")
        events = [json.loads(line) for line in raw.splitlines() if line.strip()]
        self.assertEqual([e["type"] for e in events], ["start", "progress", "result"])
        self.assertNotIn(FAKE_TOKEN, raw)
        self.assertNotIn(FAKE_COOKIE, raw)

    def test_time_budget_env_override(self) -> None:
        mod = TestVercelDeployment.mod
        with mock.patch.dict(os.environ, {mod._TIME_BUDGET_ENV: "12.5"}):
            self.assertEqual(mod._time_budget_seconds(), 12.5)
        with mock.patch.dict(os.environ, {}, clear=True):
            self.assertEqual(mod._time_budget_seconds(), 280.0)
        with mock.patch.dict(os.environ, {mod._TIME_BUDGET_ENV: "bad"}):
            self.assertEqual(mod._time_budget_seconds(), 280.0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
