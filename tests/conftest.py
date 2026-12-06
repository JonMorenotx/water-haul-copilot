from pathlib import Path

import pytest

EXAMPLES = Path(__file__).resolve().parent.parent / "examples"


@pytest.fixture
def examples():
    return EXAMPLES


@pytest.fixture(autouse=True)
def no_real_key(monkeypatch):
    # Tests never talk to the real API; individual tests set a fake key when they need one.
    monkeypatch.delenv("XAI_API_KEY", raising=False)
