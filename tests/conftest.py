from __future__ import annotations

import json
import logging
from dataclasses import replace
from types import SimpleNamespace as NS
from typing import Any

import pytest
from starlette.testclient import TestClient

from app.config import Settings
from app.main import create_app

INSTRUCTIONS = "Test instructions.\nMatch from the knowledge only.\n"
KNOWLEDGE = "Test knowledge: story 1 used the city budget office website.\n"
# A match the fake model returns unless a test sets its own text.
MATCH = {
    "kind": "subject",
    "reading": "I read this as transportation.",
    "stories": [1, 42],
    "entry_points": [],
    "tool": "",
}


class FakeStream:
    def __init__(self, script: dict[str, Any]) -> None:
        self.script = script

    async def __aenter__(self) -> FakeStream:
        return self

    async def __aexit__(self, *exc: object) -> bool:
        return False

    def __aiter__(self):
        return self._events()

    async def _events(self):
        yield NS(type="message_start")
        yield NS(type="content_block_start", content_block=NS(type="thinking"))
        yield NS(type="content_block_delta", delta=NS(type="thinking_delta", thinking=""))
        yield NS(type="content_block_start", content_block=NS(type="text"))
        yield NS(type="content_block_delta", delta=NS(type="text_delta", text=self.text()))
        if self.script.get("raise_after_text") is not None:
            raise self.script["raise_after_text"]

    def text(self) -> str:
        return self.script.get("text", json.dumps(MATCH))

    async def get_final_message(self) -> Any:
        if self.script.get("raise_after_text") is not None:
            raise self.script["raise_after_text"]
        usage = NS(
            input_tokens=12,
            output_tokens=34,
            cache_read_input_tokens=5000,
            cache_creation_input_tokens=0,
            iterations=self.script.get("iterations"),
        )
        return NS(
            stop_reason=self.script.get("stop_reason", "end_turn"),
            stop_details=self.script.get("stop_details"),
            model=self.script.get("model", "claude-opus-5-5"),
            content=[NS(type="thinking", thinking=""), NS(type="text", text=self.text())],
            usage=usage,
        )


class FakeClient:
    """Stands in for anthropic.AsyncAnthropic. Records every call."""

    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []
        self.script: dict[str, Any] = {}
        self.beta = NS(messages=NS(stream=self._stream))

    def _stream(self, **kwargs: Any) -> FakeStream:
        self.calls.append(kwargs)
        if self.script.get("raise_on_open") is not None:
            raise self.script["raise_on_open"]
        return FakeStream(self.script)


class LogCapture(logging.Handler):
    def __init__(self) -> None:
        super().__init__()
        self.lines: list[str] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.lines.append(record.getMessage())

    def events(self) -> list[dict[str, Any]]:
        return [json.loads(line) for line in self.lines]


@pytest.fixture
def settings(tmp_path) -> Settings:
    instructions = tmp_path / "instructions.md"
    knowledge = tmp_path / "knowledge.md"
    instructions.write_text(INSTRUCTIONS, encoding="utf-8")
    knowledge.write_text(KNOWLEDGE, encoding="utf-8")
    return replace(
        Settings(),
        instructions_path=instructions,
        knowledge_path=knowledge,
        max_message_chars=100,
        visitor_requests_per_hour=4,
        daily_request_ceiling=50,
    )


@pytest.fixture
def fake_client() -> FakeClient:
    return FakeClient()


@pytest.fixture
def logs():
    handler = LogCapture()
    logger = logging.getLogger("guide")
    logger.addHandler(handler)
    yield handler
    logger.removeHandler(handler)


@pytest.fixture
def make_client(settings, fake_client):
    def build(**overrides: Any) -> TestClient:
        app = create_app(replace(settings, **overrides), client=fake_client)
        return TestClient(app, client=("203.0.113.7", 50000))

    return build


@pytest.fixture
def client(make_client) -> TestClient:
    return make_client()


def read_lines(response) -> list[dict[str, Any]]:
    return [json.loads(line) for line in response.text.splitlines() if line.strip()]


def ask(text: str) -> dict[str, Any]:
    return {"question": text}
