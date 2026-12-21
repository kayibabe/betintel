# Architecture

## Consolidation map

The five repositories were inspected and the unified app keeps the strongest,
independently useful pieces of each rather than merging all code blindly.

| Source | What informed QwantEj Intelligence |
| --- | --- |
| `qwantej` | Overall product architecture: FastAPI backend, Postgres-ready schema, prediction/calibration/settlement pipeline, market catalogue, accumulator builder, CLV-ready odds snapshots, scheduler. |
| `accuej` | Same pipeline as qwantej with a more complete environment contract (direct vs RapidAPI host, settlement cadence, Bayesian estimation mode). Its `.env` conventions informed `backend/.env.example`. |
| `accatik` (matchslip) | Market-selection and accumulator philosophy: ROI registries, shadow/paper ledgers, banded tickets, market policy, walk-forward and backtest scripts, a very large test culture. Its three-band accumulator math is reflected in `services/accumulator.py`. |
| `pitchedge` | Football intelligence modules (fixtures, odds, referee/cards, paper trading) and the Poisson/value engine split. Its Python service layout informed the `services/` structure. |
| `accalab` | Empty repository - nothing to consolidate. |

The unified project is intentionally a new, self-contained codebase
(`QwantEj Intelligence`) so the original apps, databases and histories stay
untouched and usable as references.

## Layering

```
Provider (API-Football Pro / demo)
        │
        ▼
Ingestion ──► warehouse (fixtures, odds snapshots, results)
        │
        ▼
Goal model (Elo + strengths + Dixon-Coles / Negative Binomial score matrix)
        │
        ▼
Market probabilities (one shared catalogue: pricing == settlement)
        │
        ▼
Calibration (isotonic per market, identity until enough samples)
        │
        ▼
Value engine (implied, edge, fair odds, EV, Kelly)
        │
        ▼
Tier gates (A / B / C research / no value)
        │
        ├──► Single selections ──► settlement ──► performance ledger
        │
        └──► Daily accumulator centre (3 bands) ──► settlement ──► per-band metrics
```

## Design decisions

1. **One market catalogue.** `services/markets.py` defines each market once with
   a settlement function. Pricing enumerates the score matrix through that same
   function, so a probability can never describe a different bet than the one
   that gets graded.
2. **Honest probabilities.** Raw and calibrated probabilities are both stored,
   next to bookmaker implied probability, fair odds, edge, EV, historical
   performance, reliability and data quality. Nothing is inflated to look good.
3. **Tiers are gates, not guarantees.** Tier A/B require probability, EV, edge,
   historical ROI and sample size. Below that a selection is Tier C (research
   only) or no value. The accumulator builder only accepts A/B, so the system can
   legitimately produce no ticket.
4. **Permanent history.** Tickets and selections are append-only. Settlement
   updates status; it never deletes a loser.
5. **Walk-forward or nothing.** The backtester fits the model on matches strictly
   before each evaluation window and uses pre-kickoff odds snapshots only.
6. **Bands are relative risk labels.** `10.00+` is far less likely to win than
   `3.00-4.99`; a profitable high-odds strategy can still lose most days.
7. **CAT-first operations.** Malawi time drives the daily schedule and the UI
   date; storage is UTC.

## Data model (summary)

- `competitions`, `teams`
- `fixtures` (status, kickoff, goals)
- `odds_snapshots` (append-only, opening vs later lines)
- `predictions` (versioned per model version)
- `selections` (daily, permanent, with result)
- `tickets`, `ticket_legs` (banded accumulators)
- `model_scores` (backtest leaderboard)
- `bankroll_ledger`, `api_cache`, `app_settings`

## Next phases

1. Model championship with xG, Bayesian and ensemble variants.
2. CLV report from opening/closing snapshots.
3. Forward paper-trading report and production-readiness gates.
4. Postgres + Celery/Redis deployment.
5. Optional RL staking agent once enough validated history exists.
