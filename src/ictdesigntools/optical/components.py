"""Optical component grades and limits, from ``data/components.toml``.

* Connector **attenuation grades** (IEC 61753-1 / IEC 61755): the most a randomly mated
  connection may lose, on average and for 97 % of connections.
* Connector **return loss grades**: the least return loss a mated connection may have.
* **Splitter** limits (ITU-T G.671 branching components): insertion loss per path by split,
  with reflectance, directivity and uniformity.
* **Loss allowances** per mated pair and per splice: the ANSI/TIA-568.3 maxima
  (``TIA_568_3_MAX_CONNECTION_DB``, ``TIA_568_3_MAX_SPLICE_DB``), which structured-cabling
  channels budget with, and the library's own planning values (``PLANNING_CONNECTION_DB``,
  ``PLANNING_SPLICE_DB``), which link and transceiver budgets use.

>>> grade("C").max_db, grade("C").mean_db
(0.5, 0.25)
>>> return_loss_grade("1").min_db
60
>>> s = splitter(32)
>>> s.max_il_db, s.uniformity_db
(18.6, 5.0)
>>> round(combined_return_loss_db([45, 45]), 2)
41.99
>>> TIA_568_3_MAX_CONNECTION_DB, PLANNING_CONNECTION_DB
(0.75, 0.5)
"""

import math
from dataclasses import dataclass
from functools import cache
from typing import Literal

from ..data import rows
from ..errors import ICTDesignError

SPLITTER_REFLECTANCE_DB = -40.0  # G.671 clause 6.5: maximum, for every split
SPLITTER_DIRECTIVITY_DB = 50.0  # minimum
SPLITTER_UNIFORMITY_DB_PER_LOG2 = 1.0  # maximum uniformity is this × log2(outputs)


class ComponentError(ICTDesignError):
    """An unknown grade or split."""


@dataclass(frozen=True, slots=True)
class AttenuationGrade:
    grade: str
    mode: Literal["single", "multi"]
    mean_db: float  # the most the mean may be
    max_db: float  # the most at least 97 % of connections may lose
    source: str


@dataclass(frozen=True, slots=True)
class ReturnLossGrade:
    grade: str
    mode: str
    min_db: float
    source: str
    unmated_min_db: float = 0.0

    @property
    def reflectance_db(self) -> float:
        """The same limit as a reflectance: the most a mated connection may reflect."""
        return -self.min_db


@dataclass(frozen=True, slots=True)
class Splitter:
    inputs: int
    outputs: int
    min_il_db: float
    max_il_db: float
    source: str

    @property
    def slug(self) -> str:
        return f"{self.inputs}x{self.outputs}"

    @property
    def uniformity_db(self) -> float:
        """The most the loss may differ between output paths."""
        return SPLITTER_UNIFORMITY_DB_PER_LOG2 * math.log2(self.outputs)

    @property
    def reflectance_db(self) -> float:
        return SPLITTER_REFLECTANCE_DB

    @property
    def directivity_db(self) -> float:
        return SPLITTER_DIRECTIVITY_DB

    @property
    def ideal_loss_db(self) -> float:
        """The loss of an even split with no excess loss, from any input to one output:
        10·log10(outputs)."""
        return 10 * math.log10(self.outputs)


@cache
def _grades() -> dict[str, AttenuationGrade]:
    return {r["slug"].lower(): AttenuationGrade(r["slug"], r["mode"], r["mean_db"], r["max_db"],
                                                r["source"])
            for r in rows("components", "attenuation_grade")}  # fmt: skip


@cache
def _rl_grades() -> dict[str, ReturnLossGrade]:
    return {r["slug"].lower(): ReturnLossGrade(r["slug"], r["mode"], r["min_db"], r["source"],
                                               r.get("unmated_min_db", 0.0))
            for r in rows("components", "return_loss_grade")}  # fmt: skip


@cache
def _splitters() -> dict[tuple[int, int], Splitter]:
    return {(r["inputs"], r["outputs"]): Splitter(r["inputs"], r["outputs"], r["min_il_db"],
                                                  r["max_il_db"], r["source"])
            for r in rows("components", "splitter")}  # fmt: skip


def grade(name: str) -> AttenuationGrade:
    """An attenuation grade: B, C or D for single-mode, Bm or Cm for multimode."""
    found = _grades().get(name.strip().lower())
    if found is None:
        known = ", ".join(g.grade for g in _grades().values())
        raise ComponentError(f"“{name}” is not a defined attenuation grade (use {known}).")
    return found


def grades(mode: str = "") -> tuple[AttenuationGrade, ...]:
    return tuple(g for g in _grades().values() if not mode or g.mode == mode)


def return_loss_grade(name: str) -> ReturnLossGrade:
    """A return loss grade: 1 to 4 for single-mode, 2m for multimode."""
    found = _rl_grades().get(str(name).strip().lower())
    if found is None:
        known = ", ".join(g.grade for g in _rl_grades().values())
        raise ComponentError(f"“{name}” is not a defined return loss grade (use {known}).")
    return found


def splitter(outputs: int, inputs: int = 1) -> Splitter:
    """The G.671 limits for an ``inputs`` × ``outputs`` splitter."""
    found = _splitters().get((inputs, outputs))
    if found is None:
        known = ", ".join(s.slug for s in _splitters().values())
        raise ComponentError(f"G.671 sets no limits for a {inputs}x{outputs} splitter "
                             f"(it covers {known}).")  # fmt: skip
    return found


def splitters() -> tuple[Splitter, ...]:
    return tuple(_splitters().values())


@cache
def _allowances() -> dict[str, dict]:
    return {r["slug"]: r for r in rows("components", "loss_allowance")}


def loss_allowance(slug: str) -> tuple[float, float]:
    """The loss allowed per mated pair and per splice, dB: ``tia-568-3-max`` or ``planning``."""
    found = _allowances().get(slug)
    if found is None:
        raise ComponentError(f"“{slug}” is not a loss allowance (use "
                             f"{', '.join(_allowances())}).")  # fmt: skip
    return found["connection_db"], found["splice_db"]


TIA_568_3_MAX_CONNECTION_DB, TIA_568_3_MAX_SPLICE_DB = loss_allowance("tia-568-3-max")
PLANNING_CONNECTION_DB, PLANNING_SPLICE_DB = loss_allowance("planning")


def combined_return_loss_db(return_losses_db) -> float:
    """The return loss of several reflections seen together, adding their powers and ignoring
    the loss between them (the worst case): ``-10·log10(Σ 10^(-RL/10))``."""
    total = sum(10 ** (-rl / 10) for rl in return_losses_db)
    if total == 0:
        raise ComponentError("Give at least one return loss.")
    return -10 * math.log10(total)
