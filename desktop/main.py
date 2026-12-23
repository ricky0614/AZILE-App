"""AZILE デスクトップアプリの起動。

python -m desktop              アプリのウィンドウで起動（開けなければブラウザで開く）
python -m desktop --browser    ブラウザで起動（開発用）
python -m desktop --selftest   画面なしで対話を1回通して確認（ビルドの確認用）
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
import traceback
from pathlib import Path

from desktop.api import Api
from desktop.paths import web_dir

TITLE = "AZILE 傾聴トレーニング"


def selftest(out: str | None = None) -> int:
    """シナリオごとに数往復して評価まで通す（AI は使わず簡易判定で）。config/ や scenarios/ が
    アプリに正しく入っているかを、ビルド後に確かめるために使う。

    out: 結果を書き出すファイル。ウィンドウ版の Windows アプリには標準出力がないため
    （GitHub Actions ではこのファイルで結果を確かめる）。
    """
    try:
        api = Api(config_dir=Path(tempfile.mkdtemp(prefix="azile-selftest-")))
        api.llm_set(False)
        results = []
        for scenario in api.list_scenarios():
            api.start(scenario["id"])
            for text in ["それはつらかったですね。", "具体的にはどんなことがあったんですか？"]:
                reply = api.send(text)["turn"]["reply"]
                if not reply:
                    raise RuntimeError("返答が空です")
            evaluation = api.evaluate()["evaluation"]
            results.append({"scenario": scenario["id"], "total": evaluation["total"]})
        if not results:
            raise RuntimeError("シナリオがありません")
        if not (web_dir() / "index.html").exists():
            raise RuntimeError(f"画面のファイルがありません: {web_dir()}")
        report, code = {"ok": True, "scenarios": results}, 0
    except Exception as e:
        report, code = {"ok": False, "error": f"{type(e).__name__}: {e}"}, 1
    text = json.dumps(report, ensure_ascii=False)
    if out:
        Path(out).write_text(text, encoding="utf-8")
    if sys.stdout is not None:
        print(text)
    return code


def selftest_ai(out: str | None = None, model: str = "gemma3:270m") -> int:
    """同梱の AI（Ollama）を起動し、小さなモデルで発言の理解を 1 回通す（ビルドの確認用）。"""
    import time

    from azile_app import ollama as llm

    _unblock_windows_files()
    report: dict = {"ok": False, "model": model}
    api = Api(config_dir=Path(tempfile.mkdtemp(prefix="azile-selftest-")))
    try:
        report["bundled"] = api._runtime.bundled
        st = api.llm_set(True, model)
        deadline = time.monotonic() + 120
        while not st["running"] and time.monotonic() < deadline:
            time.sleep(1)
            st = api.llm_status()
        if not st["running"]:
            raise RuntimeError("同梱の AI が起動しませんでした")
        report["ollama_url"] = llm.base_url()
        api.llm_pull()
        deadline = time.monotonic() + 1200
        while api.llm_status()["pull"]["running"] and time.monotonic() < deadline:
            time.sleep(2)
        st = api.llm_status()
        if not st["has_model"]:
            raise RuntimeError(f"モデルを入れられませんでした: {st['pull']}")
        api.start(api.list_scenarios()[0]["id"])
        started = time.monotonic()
        res = api.send("それはいつ頃からですか？")
        turn = res["turn"]
        report.update(
            seconds=round(time.monotonic() - started, 1),
            source=turn["source"],
            category=turn["category"],
            topics=turn["topics"],
            reason=turn["reason"],
            reply=turn["reply"],
            error=res["status"]["understanding_error"],
        )
        # 小さなモデルなので分類の正しさは問わず、AI が判定まで通ったかで確かめる
        report["ok"] = turn["source"] == "llm"
    except Exception as e:
        report["error"] = f"{type(e).__name__}: {e}"
    finally:
        api._runtime.stop()
    text = json.dumps(report, ensure_ascii=False)
    if out:
        Path(out).write_text(text, encoding="utf-8")
    if sys.stdout is not None:
        print(text)
    return 0 if report["ok"] else 1


def _unblock_windows_files() -> None:
    """Windows で zip を展開すると、中のファイルに「インターネットから来た」印
    （Zone.Identifier）が付き、画面の部品（Python.Runtime.dll）が読み込めなくなる。
    アプリ自身のフォルダ内のファイルから、その印を外す。"""
    root = getattr(sys, "_MEIPASS", None)
    if sys.platform != "win32" or not root:
        return
    for path in Path(root).rglob("*"):
        if path.suffix.lower() in (".dll", ".pyd", ".exe"):
            try:
                os.remove(f"{path}:Zone.Identifier")
            except OSError:
                pass  # 印が無い・外せないときはそのまま


def _log_error(exc: BaseException) -> Path | None:
    """ウィンドウを開けなかった理由を、問い合わせ用にファイルへ残す。"""
    try:
        path = Path(tempfile.gettempdir()) / "AZILE-error.log"
        path.write_text(
            "".join(traceback.format_exception(type(exc), exc, exc.__traceback__)),
            encoding="utf-8",
        )
        return path
    except OSError:
        return None


def run_app() -> int:
    """ウィンドウで起動する。開けない環境では、いつものブラウザで代わりに開く。"""
    _unblock_windows_files()
    try:
        return run_window()
    except Exception as e:
        _log_error(e)
    from desktop.devserver import serve

    # タブを閉じて 5 分たつと終了する（ブラウザは裏のタブの通知を間引くため長めにする）
    serve(0, idle_exit=300)
    return 0


def run_window() -> int:
    import webview  # アプリ版でだけ必要（selftest・開発用サーバーでは読み込まない）

    webview.create_window(
        TITLE,
        url=str(web_dir() / "index.html"),
        js_api=Api(),
        width=1120,
        height=800,
        min_size=(400, 640),
    )
    webview.start()
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="azile", description=TITLE)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--browser", action="store_true", help="ブラウザで起動（開発用）")
    group.add_argument("--selftest", action="store_true", help="画面なしで動作確認")
    group.add_argument("--selftest-ai", action="store_true", help="同梱の AI の動作確認")
    parser.add_argument("--port", type=int, default=8765, help="--browser のポート")
    parser.add_argument("--selftest-out", help="--selftest の結果を書き出すファイル")
    args = parser.parse_args(argv)

    if args.selftest:
        return selftest(args.selftest_out)
    if args.selftest_ai:
        return selftest_ai(args.selftest_out)
    if args.browser:
        from desktop.devserver import serve

        serve(args.port)
        return 0
    return run_app()


if __name__ == "__main__":
    sys.exit(main())
