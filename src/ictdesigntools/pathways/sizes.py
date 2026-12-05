"""Conduit trade sizes, keyed by their metric designator (NEC 300.1(C)).

Designators are hard conversions: metric designator 27 is trade size 1, not 25.4 mm. Neither
is a dimension; each conduit type's tables give its real dimensions.
"""

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class TradeSize:
    metric: int  # metric designator
    trade: str  # trade size, as printed: "1-1/4"
    trade_in: float  # trade size as a number: 1.25

    @property
    def label(self) -> str:
        return f"{self.metric} ({self.trade})"


TRADE_SIZES = {
    size.metric: size
    for size in (
        TradeSize(16, "1/2", 0.5),
        TradeSize(21, "3/4", 0.75),
        TradeSize(27, "1", 1),
        TradeSize(35, "1-1/4", 1.25),
        TradeSize(41, "1-1/2", 1.5),
        TradeSize(53, "2", 2),
        TradeSize(63, "2-1/2", 2.5),
        TradeSize(78, "3", 3),
        TradeSize(91, "3-1/2", 3.5),
        TradeSize(103, "4", 4),
        TradeSize(129, "5", 5),
        TradeSize(155, "6", 6),
    )
}
BY_TRADE_IN = {size.trade_in: size for size in TRADE_SIZES.values()}
