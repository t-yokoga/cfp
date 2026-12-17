import pytest


@pytest.fixture(autouse=True)
def isolate_llm(monkeypatch):
    """Keep developer and CI credentials out of offline tests."""
    for name in ("GEMINI_API_KEY", "COMPATIBLE_API_KEY", "GITHUB_TOKEN"):
        monkeypatch.delenv(name, raising=False)
