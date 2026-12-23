import pytest

from azile_app.config import load_config
from azile_app.models import Understanding
from azile_app.scenario import load_scenarios


@pytest.fixture(scope="session")
def config():
    return load_config()


@pytest.fixture(scope="session")
def scenarios():
    return {s.id: s for s in load_scenarios()}


class Scripted:
    """決めておいた理解結果を順に返す（LLM の代わり。エンジンのテスト用）。"""

    def __init__(self, *results: Understanding) -> None:
        self.results = list(results)
        self.last_error = ""
        self.seen: list[tuple[str, list]] = []

    def understand(self, text, history):
        self.seen.append((text, list(history)))
        return self.results.pop(0)


@pytest.fixture
def scripted():
    return Scripted
