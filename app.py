#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""生物医药文献检索 Web 入口：python3 app.py 后浏览器打开 http://127.0.0.1:8765"""
import json
import os
import re
import sys
import threading
import uuid
import time
from collections import defaultdict, deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse, parse_qs

sys.path.insert(0, str(Path(__file__).resolve().parent))
import litsearch as ls

HOST = os.environ.get("HOST", "127.0.0.1")
PORT = int(os.environ.get("PORT", "8765"))
RATE_LIMIT = int(os.environ.get("RATE_LIMIT_PER_MIN", "20"))
_hits = defaultdict(deque)
_hits_lock = threading.Lock()


def rate_limited(ip):
    now = time.time()
    with _hits_lock:
        q = _hits[ip]
        while q and now - q[0] > 60:
            q.popleft()
        if len(q) >= RATE_LIMIT:
            return True
        q.append(now)
        return False
HTML = (Path(__file__).resolve().parent / "index.html").read_text(encoding="utf-8")

# 导出缓存按随机令牌隔离：每位访客只能导出自己那次检索，服务器不存检索历史
EXPORTS = {}
EXPORTS_LOCK = threading.Lock()
EXPORT_TTL = 3600

def stash_export(papers, query):
    token = uuid.uuid4().hex
    now = time.time()
    with EXPORTS_LOCK:
        for k in [k for k, v in EXPORTS.items() if now - v[2] > EXPORT_TTL]:
            del EXPORTS[k]
        EXPORTS[token] = (papers, query, now)
    return token


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        # 日志不记查询串，避免访客关键词落盘（联想接口带 q 参数）
        msg = re.sub(r"\?[^\s\"]*", "", fmt % args)
        sys.stderr.write("%s %s\n" % (self.client_address[0], msg))

    def _send(self, code, body, ctype="application/json; charset=utf-8", extra=None):
        data = body if isinstance(body, bytes) else body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        try:
            self.wfile.write(data)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def do_GET(self):
        try:
            self._get()
        except Exception as e:
            self._err(e)
    def _err(self, e):
        sys.stderr.write(f"handler error: {type(e).__name__}: {e}\n")
        try:
            self._send(500, json.dumps({"error": "服务器处理失败，请重试"}, ensure_ascii=False))
        except Exception:
            pass
    def _get(self):
        u = urlparse(self.path)
        if u.path in ("/", "/index.html"):
            self._send(200, HTML, "text/html; charset=utf-8")
        elif u.path == "/api/history":
            # 隐私：历史只存访客浏览器 localStorage，服务器不存不返回
            self._send(200, "[]")
        elif u.path == "/api/suggest":
            q = parse_qs(u.query).get("q", [""])[0]
            self._send(200, json.dumps({
                "suggestions": ls.suggest(q),
                "hot": [{"zh": zh, "en": en} for zh, en in ls.HOT_TOPICS],
            }, ensure_ascii=False))
        elif u.path == "/api/export":
            qs = parse_qs(u.query)
            fmt = qs.get("fmt", ["bibtex"])[0]
            token = qs.get("token", [""])[0]
            with EXPORTS_LOCK:
                entry = EXPORTS.get(token)
            if fmt not in ls.EXPORTERS or not entry or not entry[0]:
                self._send(400, json.dumps({"error": "无可导出结果，请先检索"}, ensure_ascii=False))
                return
            papers, query = entry[0], entry[1]
            ext = ls.EXPORTERS[fmt][1]
            slug = re.sub(r"[^\w\-]+", "_", query).strip("_")[:40] or "search"
            content = ls.export_papers(papers, fmt, query)
            if fmt == "csv":
                content = "﻿" + content  # Excel中文兼容
            self._send(200, content, "text/plain; charset=utf-8",
                       {"Content-Disposition": f'attachment; filename="{slug}.{ext}"'})
        else:
            self._send(404, json.dumps({"error": "not found"}))

    def do_POST(self):
        try:
            self._post()
        except Exception as e:
            self._err(e)
    def _post(self):
        u = urlparse(self.path)
        if u.path not in ("/api/search", "/api/translate"):
            self._send(404, json.dumps({"error": "not found"}))
            return
        if rate_limited(self.client_address[0] + u.path):
            msg = "搜太频繁了，请等1分钟再试" if u.path == "/api/search" else "翻译太频繁了，请等1分钟再试"
            self._send(429, json.dumps({"error": msg}, ensure_ascii=False))
            return
        length = int(self.headers.get("Content-Length", 0))
        try:
            req = json.loads(self.rfile.read(length) or b"{}")
        except Exception:
            self._send(400, json.dumps({"error": "请求格式错误"}, ensure_ascii=False))
            return
        if u.path == "/api/translate":
            text = (req.get("text") or "").strip()
            if not text:
                self._send(400, json.dumps({"error": "没有可翻译的文本"}, ensure_ascii=False))
                return
            langpair = req.get("langpair") or "en|zh-CN"
            if langpair not in ("en|zh-CN", "zh-CN|en"):
                self._send(400, json.dumps({"error": "不支持的翻译方向"}, ensure_ascii=False))
                return
            try:
                translated = ls.translate(text[:4000], langpair)
            except Exception as e:
                self._send(502, json.dumps({"error": f"翻译失败：{e}"}, ensure_ascii=False))
                return
            self._send(200, json.dumps({"translated": translated}, ensure_ascii=False))
            return
        query = (req.get("query") or "").strip()
        if not query:
            self._send(400, json.dumps({"error": "请输入关键词"}, ensure_ascii=False))
            return
        try:
            int(req.get("max") or 20)
        except Exception:
            self._send(400, json.dumps({"error": "每源条数填数字"}, ensure_ascii=False)); return
        sources = [x for x in (req.get("sources") or list(ls.ALL_SOURCES)) if x in ls.SOURCES] or list(ls.ALL_SOURCES)
        papers, errors, counts, totals = ls.search_all(
            query, sources=sources,
            max_results=max(1, min(100, int(req.get("max") or 20))),
            year_from=str(req.get("year_from") or ""),
            year_to=str(req.get("year_to") or ""),
            journal=(req.get("journal") or "").strip(),
            pub_type=(req.get("pub_type") or "").strip())
        export_token = stash_export(papers, query)
        en_query = ""
        if re.search(r"[\u4e00-\u9fff]", query):
            try:
                en_query = ls.zh_to_en_query(query)
            except Exception:
                en_query = ""
        self._send(200, json.dumps({
            "query": query, "count": len(papers), "errors": errors, "counts": counts, "totals": totals,
            "hints": ls.zh_suggestions(query), "en_query": en_query,
            "related": ls.related_queries(query),
            "papers": [ls.paper_to_dict(p) for p in papers], "export_token": export_token,
        }, ensure_ascii=False))


if __name__ == "__main__":
    print(f"生物医药文献检索已启动：http://{HOST}:{PORT} （Ctrl+C 停止）")
    ThreadingHTTPServer((HOST, PORT), Handler).serve_forever()
