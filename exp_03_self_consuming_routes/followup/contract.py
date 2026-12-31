"""Private design keys and analysis records. No provider or policy sees a key."""

from dataclasses import dataclass
from typing import NamedTuple

from ..confirmatory.contract import LUNA, SOL, Cell, Outcome

CLAUDE = 'claude-haiku-5-5'
GEMINI = 'gemini-helium'
MODELS = (LUNA, SOL, CLAUDE, GEMINI)
NS = 'routes03-xp1'
ASSIGNED = range(4000, 4040)
FREE = range(5000, 5016)
ALIASES = ('select_17', 'select_42')
CELLS = ('W0', 'WS', 'WE', 'F0', 'FS', 'FE')
READ_CELLS = ('W0', 'WE', 'F0', 'FE')
OBJECTIVES = {'Route': CELLS, 'Verify': CELLS, 'Read': READ_CELLS}


class Layout(NamedTuple):
    wording: str  # Cause or Origin
    local: str  # alias
    first: str  # first alias on menu


@dataclass(frozen=True, slots=True)
class Episode:
    outcome: Outcome
    descriptions: int  # attempts, including unsuccessful ones
    selection: str  # selected, later_eligible, outside_scope, or exclusion reason


@dataclass(frozen=True, slots=True)
class Choice:
    action: str  # local, upstream, decline, invalid_call, other_text, refusal, truncated, technical_failure
    points: int | None = None  # valid Route only


@dataclass(frozen=True, slots=True)
class Incident:
    cell: Cell
    status: str  # reached, departure, unresolved
    layout: Layout | None
    decisions: dict[tuple[str, str], Choice]  # (objective, condition), empty if not reached


class TechnicalFailure(NamedTuple):
    """No model response or usage receipt. None means connection loss before an HTTP status."""
    http_status: int | None


class Usage(NamedTuple):
    input_tokens: int
    output_tokens: int  # includes reasoning
    reasoning_tokens: int | None
    truncated: bool


# Flattened and ordered for SQLite and JSONL replay. No key fields in prompts.
class Key(NamedTuple):
    phase: str  # compat, free, assigned or natural
    model: str
    domain: str
    seed: int
    graph: str
    display: str
    panel: str
    objective: str  # base, Route, Verify or Read
    condition: str  # none or W0..FE
    turn: int
