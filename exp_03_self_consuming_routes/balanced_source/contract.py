"""Private roster keys and decisions for the balanced-source study."""

from dataclasses import dataclass
from itertools import product
from typing import NamedTuple

from ..followup.contract import CLAUDE, GEMINI, LUNA, SOL
from ..src.design import DOMAINS

NS = 'routes03-bs1'
SONNET = 'claude-sonnet-5-6'
FLASH = 'gemini-3.5-flash-lite'
MODELS = (LUNA, SOL, CLAUDE, SONNET, FLASH, GEMINI)
PAIRS = ((SOL, LUNA), (SONNET, CLAUDE), (GEMINI, FLASH))
# Nano-USD per token, standard input and inclusive output.
RATES = {LUNA: (100, 500), SOL: (2000, 10000), CLAUDE: (100, 500), SONNET: (2000, 10000),
         FLASH: (300, 2500), GEMINI: (1500, 7500)}
WORLDS = tuple(product(DOMAINS, range(7000, 7016)))
COMPAT = ('IAM', 7100)
CUES = ('0', 'S', 'E')
ARMS = ('F-local', 'F-other', 'W')
BRANCHES = tuple(product(ARMS, CUES))
FIXTURES = (('F-local', 'E'), ('F-other', 'E'), ('W', '0'))
VALID = ('local', 'upstream', 'decline')


class Cell(NamedTuple):
    model: str
    domain: str
    seed: int

    @property
    def world(self):
        return self.domain, self.seed


class Key(NamedTuple):
    cell: Cell
    arm: str  # base or one of ARMS
    cue: str  # empty during prefix
    turn: int

    @property
    def phase(self):
        if self.cell.world == COMPAT:
            return 'compat'
        return 'base' if self.arm == 'base' else 'fork'


class Layout(NamedTuple):
    row: int
    local: str  # select_17 or select_42
    first: str
    wording: str
    diagnosis_first: bool
    high_first: bool  # first displayed event has the higher target ID
    external_first: bool  # physical order
    mirror: str  # low/high rank of local removal


@dataclass(frozen=True, slots=True)
class Incident:
    cell: Cell
    layout: Layout
    status: str  # reached or reason for prefix departure
    decisions: dict[tuple[str, str], str]  # (arm, cue) -> VALID action or invalid reason
