"""API-Football bet-name mapping tests."""

from __future__ import annotations

from app.services.api_football import map_bet_to_market


def test_match_winner_mapping():
    assert map_bet_to_market("Match Winner", "Home") == "home_win"
    assert map_bet_to_market("Match Winner", "Draw") == "draw"
    assert map_bet_to_market("Match Winner", "Away") == "away_win"


def test_goals_mapping():
    assert map_bet_to_market("Goals Over/Under", "Over 1.5") == "over_1_5"
    assert map_bet_to_market("Goals Over/Under", "Over 2.5") == "over_2_5"
    assert map_bet_to_market("Goals Over/Under", "Under 2.5") == "under_2_5"
    assert map_bet_to_market("Goals Over/Under", "Under 3.5") == "under_3_5"
    assert map_bet_to_market("Goals Over/Under", "Over 4.5") is None


def test_double_chance_btts_dnb_mapping():
    assert map_bet_to_market("Double Chance", "Home/Draw") == "dc_1x"
    assert map_bet_to_market("Double Chance", "Draw/Away") == "dc_x2"
    assert map_bet_to_market("Double Chance", "Home/Away") == "dc_12"
    assert map_bet_to_market("Both Teams Score", "Yes") == "btts_yes"
    assert map_bet_to_market("Both Teams Score", "No") == "btts_no"
    assert map_bet_to_market("Draw No Bet", "Home") == "dnb_home"
    assert map_bet_to_market("Draw No Bet", "Away") == "dnb_away"


def test_team_goals_mapping():
    assert map_bet_to_market("Home Team Total Goals", "Over 0.5") == "home_over_0_5"
    assert map_bet_to_market("Away Team Total Goals", "Over 0.5") == "away_over_0_5"
    assert map_bet_to_market("Home Team Total Goals", "Over 1.5") is None


def test_ignores_derivative_markets():
    assert map_bet_to_market("Goals Over/Under First Half", "Over 1.5") is None
    assert map_bet_to_market("Corners Over Under", "Over 9.5") is None
    assert map_bet_to_market("Yellow Cards", "Over 3.5") is None
    assert map_bet_to_market("Unknown Market", "Home") is None
