"""Protocol jass-arena/1: one stateless POST /v1/act per decision with the full observation.

Seats are absolute: N=0, E=1, S=2, W=3; teams N/S and E/W; play passes from seat p to (p+3) % 4.
Cards use jass-kit codes (suit D H S C + rank A K Q J 10 9 8 7 6, e.g. "DA", "H10").
Trump modes: "D", "H", "S", "C", "OBE" (Obe-abe), "UNE" (Une-ufe); "PUSH" hands the choice to
the partner and is legal only for the forehand before a push.

Run `python -m jass_sdk.protocol <dir>` to write the JSON Schema files (protocol/v1/*.schema.json).
"""
from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Annotated, Any, Literal, Optional

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, field_validator

PROTOCOL = "jass-arena/1"
RULESET = "schieber-dup/1"

SUITS = ("D", "H", "S", "C")
RANKS = ("A", "K", "Q", "J", "10", "9", "8", "7", "6")
# Card id = 9 * suit + rank index, as in jass-kit-py and jass-engine.
CARDS = tuple(s + r for s in SUITS for r in RANKS)
TRUMPS = ("D", "H", "S", "C", "OBE", "UNE")
PUSH = "PUSH"
TRUMP_ACTIONS = TRUMPS + (PUSH,)
MAX_INFO_BYTES = 4096
MAX_TRACE_BYTES = 1_048_576

_CARD_SET = frozenset(CARDS)


def _card(value: str) -> str:
    if value not in _CARD_SET:
        raise ValueError(f"unknown card {value!r}")
    return value


Card = Annotated[str, AfterValidator(_card), Field(description="jass-kit card code, e.g. DA, H10, C6")]
Seat = Annotated[int, Field(ge=0, le=3, description="absolute seat: N=0, E=1, S=2, W=3")]
Trump = Literal["D", "H", "S", "C", "OBE", "UNE"]


class _Model(BaseModel):
    # Unknown fields are ignored, so minor protocol additions never break old bots or runners.
    model_config = ConfigDict(extra="ignore")


class Trick(_Model):
    leader: Seat
    cards: list[Card] = Field(min_length=4, max_length=4, description="in play order, from the leader")
    winner: Seat
    points: int = Field(ge=0, le=157)


class CurrentTrick(_Model):
    leader: Seat
    cards: list[Card] = Field(max_length=3, description="cards already played, in play order")


class Points(_Model):
    team_of_seat: int = Field(ge=0, le=157)
    other_team: int = Field(ge=0, le=157)


class ActRequest(_Model):
    """One decision. Everything the seat may see; no session state is needed."""

    protocol: str = PROTOCOL
    ruleset: str = RULESET
    request_id: str
    game_token: str = Field(description="opaque; differs per seat and per orientation of a duplicate deal")
    decision: Literal["trump", "card"]
    seat: Seat
    dealer: Seat
    forehand: Seat = Field(description="the seat after the dealer; chooses trump or pushes, leads trick 1")
    pushed: bool = False
    declarer: Optional[Seat] = Field(None, description="seat that declared trump; null during the trump phase")
    trump: Optional[Trump] = None
    hand: list[Card] = Field(max_length=9)
    tricks: list[Trick] = Field(default_factory=list, max_length=9)
    current_trick: Optional[CurrentTrick] = None
    points: Points = Field(default_factory=lambda: Points(team_of_seat=0, other_team=0))
    legal_actions: list[str] = Field(min_length=1)
    time_budget_ms: int = Field(gt=0, description="the real per-decision limit enforced by the runner")
    rng_seed: int = Field(ge=0, lt=2**63)

    @field_validator("legal_actions")
    @classmethod
    def _legal(cls, v: list[str]) -> list[str]:
        bad = [a for a in v if a not in _CARD_SET and a not in TRUMP_ACTIONS]
        if bad:
            raise ValueError(f"unknown actions {bad}")
        return v

    # Relative seats (play order N -> W -> S -> E): the SDK's convenience view.
    @property
    def partner(self) -> int:
        return (self.seat + 2) % 4

    @property
    def left(self) -> int:
        """The seat that plays right after this one."""
        return (self.seat + 3) % 4

    @property
    def right(self) -> int:
        """The seat that plays right before this one."""
        return (self.seat + 1) % 4


Observation = ActRequest


class ActResponse(_Model):
    action: str = Field(description="one of the request's legal_actions")
    info: Optional[dict[str, Any]] = Field(None, description="optional bot log, at most 4 KB as JSON")
    trace: Optional[dict[str, str]] = Field(
        None, description="optional long log, e.g. an LLM's reasoning and reply text; kept in the private records "
        "only, never published; at most 1 MB as UTF-8 JSON (longer strings lose their start, the response still counts)")

    @field_validator("info")
    @classmethod
    def _small(cls, v: Optional[dict[str, Any]]) -> Optional[dict[str, Any]]:
        if v is not None and len(json.dumps(v)) > MAX_INFO_BYTES:
            raise ValueError(f"info is larger than {MAX_INFO_BYTES} bytes")
        return v

    @field_validator("trace")
    @classmethod
    def _cut(cls, v: Optional[dict[str, str]]) -> Optional[dict[str, str]]:
        """A log never changes play: an oversized trace is cut (the longest string loses its start), not refused."""
        if v is None:
            return v
        v = dict(v)
        while (excess := len(json.dumps(v, ensure_ascii=False).encode()) - MAX_TRACE_BYTES) > 0:
            key = max(v, key=lambda k: len(v[k]))
            v[key] = "\u2026" + v[key][excess + 16:]  # UTF-8 bytes, cut as characters: at least `excess`
        return v


class InfoResponse(_Model):
    name: str
    version: str
    protocols: list[str] = Field(default_factory=lambda: [PROTOCOL])
    rulesets: list[str] = Field(default_factory=lambda: [RULESET])
    deterministic: bool = Field(False, description="same request (incl. rng_seed) -> same action")
    max_concurrency: int | None = Field(
        None, ge=1, description="requests this endpoint answers at once without slowing down; the runner never "
        "sends more (absent: 1)")


SCHEMAS: dict[str, type[BaseModel]] = {
    "act_request": ActRequest,
    "act_response": ActResponse,
    "info_response": InfoResponse,
}


def write_schemas(directory: str | Path) -> list[Path]:
    out = Path(directory)
    out.mkdir(parents=True, exist_ok=True)
    paths = []
    for name, model in SCHEMAS.items():
        path = out / f"{name}.schema.json"
        path.write_text(json.dumps(model.model_json_schema(), indent=2, sort_keys=True) + "\n")
        paths.append(path)
    return paths


if __name__ == "__main__":  # pragma: no cover
    for p in write_schemas(sys.argv[1] if len(sys.argv) > 1 else "protocol/v1"):
        print(p)
