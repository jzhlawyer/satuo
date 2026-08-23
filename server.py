# -*- coding: utf-8 -*-
"""洒脱 · 本地服务

只监听 127.0.0.1,全部处理在本机完成,不上传任何内容。
仅用 Python 标准库,无需 pip install。

接口:
  GET  /                     页面
  POST /api/redact           {text, enabled_types, custom_words} → 脱敏结果
  POST /api/restore          {text, mapping} → 还原结果
  POST /api/import?filename= 原始字节(docx/txt/md) → 提取出的纯文本
  POST /api/shutdown         停止服务(供页面「退出」按钮使用)
"""

import io
import json
import os
import re
import threading
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs
from xml.etree import ElementTree

import redactor

HOST = "127.0.0.1"
PORT = 8866
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
PAGE = os.path.join(BASE_DIR, "static", "index.html")

W_NS = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


def extract_docx(data: bytes) -> str:
    """从 docx(本质是 zip)里按段落提取纯文本"""
    paragraphs = []
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        with z.open("word/document.xml") as f:
            root = ElementTree.parse(f).getroot()
    for p in root.iter(W_NS + "p"):
        runs = [t.text or "" for t in p.iter(W_NS + "t")]
        paragraphs.append("".join(runs))
    return "\n".join(paragraphs)


def extract_text(filename: str, data: bytes) -> str:
    ext = os.path.splitext(filename.lower())[1]
    if ext == ".docx":
        return extract_docx(data)
    if ext in (".txt", ".md", ""):
        for enc in ("utf-8", "gb18030"):
            try:
                return data.decode(enc)
            except UnicodeDecodeError:
                continue
        return data.decode("utf-8", errors="replace")
    raise ValueError("暂不支持 %s 格式,请先转为 .txt / .md / .docx" % (ext or "该"))


class Handler(BaseHTTPRequestHandler):
    server_version = "Satuo/1.0"

    # 静默访问日志
    def log_message(self, *args):
        pass

    def _json(self, obj, status=200):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _error(self, msg, status=400):
        self._json({"error": msg}, status)

    def _body(self):
        length = int(self.headers.get("Content-Length") or 0)
        return self.rfile.read(length)

    def do_GET(self):
        path = urlparse(self.path).path
        if path == "/" or path == "/index.html":
            with open(PAGE, "rb") as f:
                body = f.read()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        elif path == "/api/health":
            self._json({"ok": True})
        else:
            self._error("not found", 404)

    def do_POST(self):
        parsed = urlparse(self.path)
        path = parsed.path
        try:
            if path == "/api/redact":
                req = json.loads(self._body() or b"{}")
                result = redactor.redact(
                    req.get("text") or "",
                    req.get("enabled_types") or {},
                    req.get("custom_words") or [],
                )
                self._json(result)
            elif path == "/api/restore":
                req = json.loads(self._body() or b"{}")
                self._json({
                    "restored": redactor.restore(
                        req.get("text") or "", req.get("mapping") or {})
                })
            elif path == "/api/import":
                filename = parse_qs(parsed.query).get("filename", [""])[0]
                self._json({"text": extract_text(filename, self._body())})
            elif path == "/api/shutdown":
                self._json({"ok": True})
                threading.Thread(target=self.server.shutdown, daemon=True).start()
            else:
                self._error("not found", 404)
        except ValueError as e:
            self._error(str(e))
        except Exception as e:  # noqa: BLE001 - 统一兜底,避免页面无响应
            self._error("处理失败:%s" % e, 500)


def main():
    server = ThreadingHTTPServer((HOST, PORT), Handler)
    print("洒脱已启动: http://%s:%d/" % (HOST, PORT))
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    print("洒脱已停止")


if __name__ == "__main__":
    main()
