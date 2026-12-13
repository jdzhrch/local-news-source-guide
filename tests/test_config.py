from __future__ import annotations

import pytest

from app.config import DEFAULT_EFFORT, EFFORTS, MODEL_MAX_OUTPUT_TOKENS, Settings
from app.match import load_system


def test_settings_from_env(monkeypatch):
    monkeypatch.setenv("MAX_MESSAGE_CHARS", "700")
    monkeypatch.setenv("CACHE_TTL", "1h")
    s = Settings.from_env()
    assert s.max_message_chars == 700 and s.cache_ttl == "1h"
    monkeypatch.setenv("MAX_MESSAGE_CHARS", "lots")
    with pytest.raises(ValueError, match="MAX_MESSAGE_CHARS"):
        Settings.from_env()
    monkeypatch.setenv("MAX_MESSAGE_CHARS", "700")
    monkeypatch.setenv("CACHE_TTL", "forever")
    with pytest.raises(ValueError, match="CACHE_TTL"):
        Settings.from_env()


def test_effort_and_output_limit_from_env(monkeypatch):
    s = Settings.from_env()
    assert s.effort == DEFAULT_EFFORT == "medium"
    assert s.max_output_tokens == MODEL_MAX_OUTPUT_TOKENS
    for value in EFFORTS:
        monkeypatch.setenv("EFFORT", value.upper())
        assert Settings.from_env().effort == value
    monkeypatch.setenv("EFFORT", "extreme")
    with pytest.raises(ValueError, match="EFFORT"):
        Settings.from_env()
    monkeypatch.delenv("EFFORT")
    monkeypatch.setenv("MAX_OUTPUT_TOKENS", "32000")
    assert Settings.from_env().max_output_tokens == 32000
    monkeypatch.setenv("MAX_OUTPUT_TOKENS", str(MODEL_MAX_OUTPUT_TOKENS + 1))
    with pytest.raises(ValueError, match="at most"):
        Settings.from_env()


def test_server_names_the_copy_step_when_knowledge_is_missing(tmp_path):
    instructions = tmp_path / "instructions.md"
    instructions.write_text("Be brief.", encoding="utf-8")
    settings = Settings(instructions_path=instructions, knowledge_path=tmp_path / "knowledge.md")
    with pytest.raises(FileNotFoundError, match="copy_guide.py"):
        load_system(settings)
