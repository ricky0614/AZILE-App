"""ブラウザで画面を確認するための簡易サーバー（開発用）。

    python -m desktop --browser

画面は desktop/web をそのまま配り、POST /api/<操作名> で Api を呼ぶ。
アプリ版（pywebview）と同じ Api を使うので、動きは同じになる。
"""

from __future__ import annotations

import json
import socket
import sys
import threading
import time
import webbrowser
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

from desktop.api import Api
from desktop.paths import web_dir


class _Handler(SimpleHTTPRequestHandler):
    api: Api
    last_beat: float = 0.0

    def do_POST(self) -> None:  # noqa: N802 (http.server の決まった名前)
        if self.path == "/heartbeat":
            _Handler.last_beat = time.monotonic()
            self.send_response(204)
            self.end_headers()
            return
        if not self.path.startswith("/api/"):
            self.send_error(404)
            return
        method = self.path.removeprefix("/api/")
        if method.startswith("_") or not callable(getattr(self.api, method, None)):
            self.send_error(404)
            return
        length = int(self.headers.get("Content-Length") or 0)
        try:
            args = json.loads(self.rfile.read(length) or b"[]")
            body, status = {"result": getattr(self.api, method)(*args)}, 200
        except Exception as e:  # 画面にエラー内容を返す
            body, status = {"error": str(e)}, 400
        data = json.dumps(body, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args) -> None:  # アクセスログは出さない
        pass


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def serve(port: int = 8765, open_browser: bool = True, idle_exit: float | None = None) -> None:
    """port=0 なら空いているポートを使う。

    idle_exit: 画面からの合図（/heartbeat）がこの秒数途切れたら終了する。
    ウィンドウを開けずブラウザで代わりに起動したとき、タブを閉じたらアプリを終わらせるため。
    """
    if port == 0:
        port = _free_port()
    handler = partial(_Handler, directory=str(web_dir()))
    _Handler.api = Api()
    _Handler.last_beat = time.monotonic()
    server = ThreadingHTTPServer(("127.0.0.1", port), handler)
    url = f"http://127.0.0.1:{port}/"
    if idle_exit is None and sys.stdout is not None:
        print(f"AZILE-App（開発用）: {url}  （Ctrl+C で終了）")
    if open_browser:
        webbrowser.open(url)
    if idle_exit:

        def watch() -> None:
            while time.monotonic() - _Handler.last_beat < idle_exit:
                time.sleep(5)
            server.shutdown()

        threading.Thread(target=watch, daemon=True).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
