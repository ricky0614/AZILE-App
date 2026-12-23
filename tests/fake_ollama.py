"""テスト用の偽 Ollama（/api/tags, /api/chat, /api/pull だけ）。"""

from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

DEFAULT_REPLY = json.dumps(
    {
        "category": "deep_question",
        "topics": ["since"],
        "flags": [],
        "reason": "いつからか尋ねている",
    }
)


class FakeOllama:
    def __init__(
        self,
        models=("gemma3:4b",),
        reply=DEFAULT_REPLY,
        port=0,
    ):
        self.models = list(models)
        self.reply = reply
        self.requests: list[dict] = []
        self.blocked = False  # True: 公式の配布元につながらない（hf.co は取れる）
        self.blobs: dict[str, int] = {}
        self.pull_error = ""  # 例: プロキシのログインが必要なときのエラー
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def _json(self, body, status=200):
                data = json.dumps(body, ensure_ascii=False).encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def do_GET(self):  # noqa: N802
                self._json({"models": [{"name": m} for m in fake.models]})

            def _lines(self, lines):
                data = "".join(json.dumps(x) + "\n" for x in lines).encode()
                self.send_response(200)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def do_POST(self):  # noqa: N802
                raw = self.rfile.read(int(self.headers["Content-Length"]))
                if self.path.startswith("/api/blobs/"):
                    fake.blobs[self.path.rsplit("/", 1)[1]] = len(raw)
                    self.send_response(201)
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                body = json.loads(raw)
                fake.requests.append({"path": self.path, **body})
                if self.path == "/api/pull" and fake.pull_error:
                    self._lines([{"error": fake.pull_error}])
                elif self.path == "/api/pull" and fake.blocked and "hf.co" not in body["model"]:
                    self._lines([{"error": "pull model manifest: connection refused"}])
                elif self.path == "/api/copy":
                    fake.models.append(body["destination"])
                    self._json({})
                elif self.path == "/api/create":
                    assert all(v in fake.blobs for v in body["files"].values())
                    fake.models.append(body["model"])
                    self._lines([{"status": "success"}])
                elif self.path == "/api/chat":
                    content = fake.reply(body) if callable(fake.reply) else fake.reply
                    self._json({"message": {"role": "assistant", "content": content}})
                elif self.path == "/api/pull":
                    lines = [
                        {"status": "pulling", "total": 100, "completed": 50},
                        {"status": "success"},
                    ]
                    data = "".join(json.dumps(x) + "\n" for x in lines).encode()
                    self.send_response(200)
                    self.send_header("Content-Length", str(len(data)))
                    self.end_headers()
                    self.wfile.write(data)
                    fake.models.append(body["model"])
                else:
                    self._json({"error": "not found"}, 404)

            def log_message(self, *args):
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()
