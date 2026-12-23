"""画面（JavaScript）から呼ばれる窓口。

画面とのやりとりは JSON にできる dict / list だけで行う。
pywebview（アプリのウィンドウ）と devserver（ブラウザでの確認用）の両方から同じものを使う。
"""

from __future__ import annotations

import re
import time
from pathlib import Path
from threading import Lock

from azile.knowledge import load_all_scenarios, load_keywords
from azile.models import ConsultantState, EvaluationResult, Stage, Turn
from azile.session import Knowledge
from azile_app import ollama as llm
from azile_app.session import AppSession
from azile_app.understanding import Understander, Understanding, load_config
from desktop import ollama_runtime
from desktop.ollama_runtime import OllamaRuntime
from desktop.settings import Settings

LEARNING = "learning"  # 相談者の状態・発言の理解を見ながら練習する
PRACTICE = "practice"  # 対話中は状態を隠す（終了後の振り返りでは見られる）
MODES = (LEARNING, PRACTICE)


def _needs_proxy_login(error: str) -> bool:
    return "Proxy Authentication Required" in error or "407" in error


def _choose_gguf() -> str | None:
    """アプリのウィンドウで、モデルファイルを選んでもらう。"""
    try:
        import webview
    except ImportError as e:
        raise ValueError("ファイルの読み込みはアプリ版で使えます") from e
    if not webview.windows:
        raise ValueError("ファイルの読み込みはアプリ版で使えます")
    dialog = getattr(webview, "FileDialog", None)
    kind = dialog.OPEN if dialog else webview.OPEN_DIALOG
    picked = webview.windows[0].create_file_dialog(
        kind, file_types=("モデルファイル (*.gguf)", "すべてのファイル (*.*)")
    )
    return picked[0] if picked else None


class Api:
    """画面から呼べる操作。メソッド名はそのまま JavaScript から呼ばれる。"""

    def __init__(self, config_dir: Path | None = None, chat=None) -> None:
        self._config_dir = config_dir
        self._settings = Settings.load(config_dir)
        self._puller = llm.Puller()
        self._runtime = OllamaRuntime()
        self._lock = Lock()
        self._config = load_config()
        self._knowledge = Knowledge.load_default()
        self._keywords = load_keywords()
        self._scenarios = {s.id: s for s in load_all_scenarios()}
        self._chat = chat  # テスト用に LLM を差し替える
        self._session: AppSession | None = None
        self._mode = LEARNING

    # ---------------------------------------------------------------- 変換

    @staticmethod
    def _state(state: ConsultantState) -> dict:
        return {
            "trust": state.trust,
            "emotion": state.emotion,
            "stage": state.stage.value,
            "stage_name": state.stage.display_name,
            "turn": state.turn,
        }

    def _turn(self, turn: Turn, u: Understanding) -> dict:
        c = turn.classification
        scenario = self._session.scenario
        segments = []
        for i, seg in enumerate(c.segments):
            topics = []
            for fid in (u.topics or [])[i] if u.topics and i < len(u.topics) else []:
                fact = scenario.fact(fid)
                topics.append("・".join(fact.topics[:2]) if fact and fact.topics else fid)
            segments.append(
                {
                    "text": seg.text,
                    "labels": [lbl.display_name for lbl in (seg.matched_labels or [seg.label])],
                    "topics": topics,
                }
            )
        return {
            "index": turn.index,
            "user_text": turn.user_text,
            "reply": turn.reply,
            "label": c.label.value,
            "label_name": c.label.display_name,
            "labels": [lbl.display_name for lbl in (c.matched_labels or [c.label])],
            "segments": segments,
            "reason": u.reason,
            "source": u.source,
            "before": self._state(turn.state_before),
            "after": self._state(turn.state_after),
            "resistant": turn.state_after.stage == Stage.RESISTANT,
        }

    def _turns(self, session: AppSession) -> list[dict]:
        return [
            self._turn(t, u) for t, u in zip(session.turns, session.understandings, strict=True)
        ]

    @staticmethod
    def _evaluation(result: EvaluationResult) -> dict:
        return {
            "total": result.total,
            "max_total": result.max_total,
            "categories": [
                {"key": c.key, "name": c.name, "score": c.score, "max": c.max_score}
                for c in result.categories
            ],
            "feedback": [
                {"kind": f.kind, "message": f.message, "turn_index": f.turn_index}
                for f in result.feedback
            ],
        }

    # ---------------------------------------------------------------- 一覧

    def list_scenarios(self) -> list[dict]:
        return [
            {
                "id": s.id,
                "title": s.title,
                "description": s.description,
                "consultant_name": s.consultant_name,
                "consultant_profile": s.consultant_profile,
            }
            for s in self._scenarios.values()
        ]

    def labels(self) -> list[dict]:
        return [
            {"id": d.label.value, "name": d.label.display_name, "description": d.description}
            for d in self._config.labels
        ]

    # ---------------------------------------------------------------- 対話

    def start(self, scenario_id: str, mode: str = LEARNING) -> dict:
        if scenario_id not in self._scenarios:
            raise ValueError(f"シナリオがありません: {scenario_id}")
        if mode not in MODES:
            raise ValueError(f"練習モードが不正です: {mode}")
        if self._settings.llm_enabled:
            self._runtime.ensure()
        with self._lock:
            scenario = self._scenarios[scenario_id]
            understander = Understander(
                self._config,
                scenario,
                self._keywords,
                use_llm=self._settings.llm_enabled,
                model=self._settings.llm_model,
                chat=self._chat,
            )
            self._session = AppSession(scenario, self._knowledge, understander=understander)
            self._mode = mode
            return self.status()

    def send(self, text: str) -> dict:
        with self._lock:
            session = self._require_session()
            if not isinstance(text, str) or not text.strip():
                raise ValueError("発言を入力してください")
            if session.finished:
                raise ValueError("やりとりの上限に達しました")
            turn = session.send(text)
            return {"turn": self._turn(turn, session.understandings[-1]), "status": self.status()}

    def status(self) -> dict:
        session = self._require_session()
        s = session.scenario
        return {
            "scenario": {
                "id": s.id,
                "title": s.title,
                "consultant_name": s.consultant_name,
                "consultant_profile": s.consultant_profile,
            },
            "mode": self._mode,
            "opening": session.opening,
            "state": self._state(session.state),
            "max_turns": session.max_turns,
            "finished": session.finished,
            "turns": self._turns(session),
            "understanding_error": session.understander.last_error,
        }

    def evaluate(self) -> dict:
        with self._lock:
            session = self._require_session()
            if not session.turns:
                raise ValueError("まだ発言がありません")
            initial = session.turns[0].state_before
            return {
                "evaluation": self._evaluation(session.evaluate()),
                "history": [self._state(initial)]
                + [self._state(t.state_after) for t in session.turns],
                "turns": self._turns(session),
            }

    def _require_session(self) -> AppSession:
        if self._session is None:
            raise ValueError("練習が始まっていません")
        return self._session

    # ---------------------------------------------------------------- AI（Ollama）

    def llm_status(self) -> dict:
        if self._settings.llm_enabled:
            self._runtime.ensure()
        models = llm.installed_models()
        model = self._settings.llm_model
        return {
            "enabled": self._settings.llm_enabled,
            "model": model,
            "bundled": self._runtime.bundled,
            "starting": models is None and self._runtime.starting,
            "failed": models is None and self._runtime.failed,
            "running": models is not None,
            "has_model": bool(models) and llm.has_model(models, model),
            "models": models or [],
            "pull": self._puller.progress.as_dict(),
            "proxy_auth_needed": _needs_proxy_login(self._puller.progress.error),
            "proxy": ollama_runtime.system_proxy() or "",
        }

    def llm_set(self, enabled: bool, model: str | None = None) -> dict:
        if model is not None:
            model = model.strip()
            if not re.fullmatch(r"[\w.\-/]+(:[\w.\-]+)?", model):
                raise ValueError(f"モデル名が不正です: {model}")
            self._settings.llm_model = model
        self._settings.llm_enabled = bool(enabled)
        self._settings.save(self._config_dir)
        return self.llm_status()

    def _wait_ready(self) -> None:
        self._runtime.ensure()
        for _ in range(40):  # 同梱の Ollama を起動した直後は、応答するまで少し待つ
            if llm.installed_models() is not None or not self._runtime.starting:
                break
            time.sleep(0.5)
        if llm.installed_models() is None:
            raise ValueError("AI の準備ができていません。少し待ってからもう一度押してください")

    def llm_pull(self) -> dict:
        self._wait_ready()
        self._puller.start(self._settings.llm_model)
        return self.llm_status()

    def llm_proxy_login(self, user: str, password: str) -> dict:
        """ログインが必要なプロキシの ID とパスワードを AI に渡し、ダウンロードし直す。
        パスワードはファイルに保存しない（アプリを閉じると消える）。"""
        if not isinstance(user, str) or not user.strip() or not isinstance(password, str):
            raise ValueError("ID とパスワードを入力してください")
        if not self._runtime.bundled:
            raise ValueError("パソコンに入っている Ollama を使っているため、ここでは設定できません")
        self._runtime.proxy_auth = (user.strip(), password)
        self._runtime.restart()
        return self.llm_pull()

    def llm_import(self, path: str | None = None) -> dict:
        """手元のモデルファイル（.gguf）を読み込む。path が無ければファイルを選ぶ画面を出す。"""
        if path is None:
            path = _choose_gguf()
        if not path:
            return self.llm_status()
        self._wait_ready()
        self._puller.start_import(self._settings.llm_model, path)
        return self.llm_status()
