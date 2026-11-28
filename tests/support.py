"""Helpers shared by the test modules: fixture loading and a fake model."""

from __future__ import annotations

import pathlib

FIXTURES = pathlib.Path(__file__).resolve().parent / "fixtures"


def fixture(name: str) -> str:
    return (FIXTURES / name).read_text(encoding="utf-8", errors="replace")


class FakeLlm:
    """Stands in for :class:`localscout.llm.Llm`.

    ``replies`` is consumed in call order; the last reply repeats. Every call is
    recorded so tests can assert what the pipeline actually sent to the model.
    """

    def __init__(self, replies, available=True):
        self.replies = list(replies)
        self.available_flag = available
        self.calls = []
        self.usage = []

    def available(self) -> bool:
        return self.available_flag

    def chat(self, messages, *, max_tokens=None, temperature=0.2, schema=None):
        self.calls.append({"messages": messages, "schema": schema})
        if not self.replies:
            return ""
        reply = self.replies.pop(0) if len(self.replies) > 1 else self.replies[0]
        if isinstance(reply, Exception):
            raise reply
        return reply

    def total_tokens(self):
        return 0, 0
