"""Check the question the page sends before it reaches the model.

The page may send only {"question": "<text>"}. Anything else is refused, so a
client cannot add history, system text, content blocks, cache markers or
tools. Each question stands alone.
"""

from __future__ import annotations

import json

from .config import Settings

TOO_LARGE = "The question is too long."


class InvalidRequest(ValueError):
    """The request body breaks a rule. The message is safe to show the visitor."""

    def __init__(self, message: str, status: int = 400, code: str = "invalid") -> None:
        super().__init__(message)
        self.status = status
        self.code = code


def parse_question(body: bytes, settings: Settings) -> str:
    if len(body) > settings.max_body_bytes:
        raise InvalidRequest(TOO_LARGE, 413)
    try:
        data = json.loads(body)
    except (ValueError, RecursionError) as exc:
        # ValueError covers bad JSON, bad UTF-8 and numbers too long to convert.
        raise InvalidRequest("The request could not be read.") from exc
    if not isinstance(data, dict) or set(data) != {"question"}:
        raise InvalidRequest("The request must contain only a question.")
    question = data["question"]
    if not isinstance(question, str):
        raise InvalidRequest("The question must be plain text.")
    try:
        question.encode("utf-8")
    except UnicodeEncodeError as exc:
        raise InvalidRequest("The question contains characters that cannot be sent.") from exc
    question = question.strip()
    if not question:
        raise InvalidRequest("The question cannot be empty.")
    if len(question) > settings.max_message_chars:
        raise InvalidRequest(
            f"Please keep the question under {settings.max_message_chars} characters."
        )
    return question
