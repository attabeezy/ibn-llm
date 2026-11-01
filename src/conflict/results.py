"""Structured, serializable outcomes shared by the release parser and checker."""
from __future__ import annotations
from dataclasses import dataclass, field
from typing import Literal
from conflict.rule import Rule

ParseStatus = Literal["accepted", "malformed", "unsupported", "invalid_semantics"]
Outcome = Literal["analyzed", "malformed", "unsupported", "invalid_semantics", "unknown_context"]


@dataclass(frozen=True)
class ParseResult:
    controller: str
    raw: str
    status: ParseStatus
    rule: Rule | None = None
    reasons: tuple[str, ...] = ()
    error: Exception | None = field(default=None, repr=False, compare=False)

    def to_dict(self) -> dict:
        return {"controller": self.controller, "raw": self.raw, "status": self.status,
                "reasons": list(self.reasons), "rule": self.rule.to_dict() if self.rule else None,
                "assumptions": list(self.rule.assumptions) if self.rule else []}


@dataclass(frozen=True)
class PairAnalysis:
    outcome: Outcome
    parses: tuple[ParseResult, ParseResult]
    context: str
    relation: str | None = None
    action_equal: bool | None = None
    priority: str | None = None
    interaction: bool | None = None
    explanation: str | None = None
    reasons: tuple[str, ...] = ()
    legacy_type: str | None = None

    def to_dict(self) -> dict:
        return {"outcome": self.outcome, "parses": [p.to_dict() for p in self.parses],
                "context": self.context, "relation": self.relation,
                "action_equal": self.action_equal, "priority": self.priority,
                "interaction": self.interaction, "explanation": self.explanation,
                "reasons": list(self.reasons), "legacy_type": self.legacy_type}
