"""Market catalogue: codes, labels, families and settlement rules.

Every market is defined once here and used by the probability engine,
the accumulator builder and the settlement service.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

WON = "WON"
LOST = "LOST"
VOID = "VOID"
PENDING = "PENDING"


@dataclass(frozen=True)
class Market:
    code: str
    label: str
    family: str
    priority: str
    # (home_goals, away_goals) -> WON / LOST / VOID
    settle: Callable[[int, int], str]

    def outcome(self, home_goals: int, away_goals: int) -> str:
        return self.settle(home_goals, away_goals)


def _over(line: float) -> Callable[[int, int], str]:
    return lambda h, a: WON if h + a > line else LOST


def _under(line: float) -> Callable[[int, int], str]:
    return lambda h, a: WON if h + a < line else LOST


MARKETS: dict[str, Market] = {}


def _register(market: Market) -> None:
    MARKETS[market.code] = market


_register(Market("home_win", "Home win", "1X2", "medium",
                 lambda h, a: WON if h > a else LOST))
_register(Market("draw", "Draw", "1X2", "medium",
                 lambda h, a: WON if h == a else LOST))
_register(Market("away_win", "Away win", "1X2", "medium",
                 lambda h, a: WON if a > h else LOST))
_register(Market("dc_1x", "Double chance 1X", "DOUBLE_CHANCE", "high",
                 lambda h, a: WON if h >= a else LOST))
_register(Market("dc_x2", "Double chance X2", "DOUBLE_CHANCE", "high",
                 lambda h, a: WON if a >= h else LOST))
_register(Market("dc_12", "Double chance 12", "DOUBLE_CHANCE", "high",
                 lambda h, a: WON if h != a else LOST))
_register(Market("dnb_home", "Draw no bet - home", "DNB", "medium",
                 lambda h, a: VOID if h == a else (WON if h > a else LOST)))
_register(Market("dnb_away", "Draw no bet - away", "DNB", "medium",
                 lambda h, a: VOID if h == a else (WON if a > h else LOST)))
_register(Market("over_1_5", "Over 1.5 goals", "GOALS", "high", _over(1.5)))
_register(Market("under_1_5", "Under 1.5 goals", "GOALS", "high", _under(1.5)))
_register(Market("over_2_5", "Over 2.5 goals", "GOALS", "high", _over(2.5)))
_register(Market("under_2_5", "Under 2.5 goals", "GOALS", "high", _under(2.5)))
_register(Market("over_3_5", "Over 3.5 goals", "GOALS", "high", _over(3.5)))
_register(Market("under_3_5", "Under 3.5 goals", "GOALS", "high", _under(3.5)))
_register(Market("btts_yes", "Both teams to score - Yes", "BTTS", "medium",
                 lambda h, a: WON if h >= 1 and a >= 1 else LOST))
_register(Market("btts_no", "Both teams to score - No", "BTTS", "medium",
                 lambda h, a: WON if h == 0 or a == 0 else LOST))
_register(Market("home_over_0_5", "Home team over 0.5 goals", "TEAM_GOALS", "high",
                 lambda h, a: WON if h >= 1 else LOST))
_register(Market("away_over_0_5", "Away team over 0.5 goals", "TEAM_GOALS", "high",
                 lambda h, a: WON if a >= 1 else LOST))


def get_market(code: str) -> Market:
    try:
        return MARKETS[code]
    except KeyError as exc:  # pragma: no cover - defensive
        raise ValueError(f"Unknown market: {code}") from exc


def market_label(code: str) -> str:
    market = MARKETS.get(code)
    return market.label if market else code
