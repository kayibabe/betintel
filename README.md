# QwantEj Intelligence

One consolidated football betting intelligence app: honest probabilities, market
selection and a tracked daily accumulator centre.

Built by consolidating the strongest components of `qwantej`, `accuej`, `accatik`
(matchslip), `pitchedge` and `accalab` (empty) into a single FastAPI + React
application.

> **Honest framing.** No model can guarantee daily wins or a high hit rate. The
> system is built to find positive expected value, to show its probabilities
> honestly, and to say **NO BET TODAY** when nothing validates. A 60% hit rate
> with +EV beats an 85% hit rate at bad odds.

---

## What it does

- **Honest probability engine** - Elo ratings + time-decayed attack/defence
  strengths + a Dixon-Coles score matrix with Negative Binomial marginals.
  Every market (1X2, Over/Under, BTTS, Double Chance, Draw No Bet, team goals) is
  derived from the same matrix, so pricing and settlement can never disagree.
- **Market selection** - compares calibrated model probability against bookmaker
  odds: implied probability, probability edge, fair odds, expected value and a
  full audit trail (historical hit rate/ROI/sample, reliability, data quality).
- **Tier gates** - Tier A / B / C (research only) / no value, fully configurable.
  Nothing is forced.
- **Daily Accumulator Centre** - one tracked ticket per band every day:
  - `3.00 - 4.99` lower odds / lower risk
  - `5.00 - 9.99` medium odds / medium risk
  - `10.00+` high odds / high risk
  - No duplicate fixtures, league concentration cap, exact generation-time odds
    recorded, independent-legs probability (with a same-league haircut), and
    automatic settlement.
- **Performance intelligence** - ROI, hit rate, net profit, max drawdown and an
  equity curve per band and per market. Losing tickets are never deleted.
- **Calibration lab** - isotonic calibration per market, Brier score, log loss,
  ECE and calibration curves (raw vs calibrated).
- **Walk-forward backtesting** - purged by construction: each window is trained
  only on earlier matches; odds come from snapshots captured before kickoff.
- **API-Football Pro integration** - direct API host, server-side key, response
  caching and rate limiting.
- **Daily automation** - optional APScheduler jobs in Malawi time (CAT):
  05:00 sync/settle, 06:00 fixtures, 07:00 model, 08:00 odds refresh,
  08:30 accumulators, settlement sweep every 10 minutes.

## Stack

| Layer | Technology |
| --- | --- |
| Backend | Python 3.11+, FastAPI, SQLAlchemy 2 |
| Frontend | React 19, TypeScript, Vite |
| Database | SQLite for local dev, PostgreSQL for production |
| Statistics | NumPy, SciPy, scikit-learn |
| Automation | APScheduler (Celery/Redis is the next step for multi-worker) |
| Data | API-Football Pro (fixtures, odds, results) |

## Quick start (Windows)

### 1. Backend

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
copy .env.example .env
# edit .env and set API_FOOTBALL_KEY (keep it server-side!)
python -m uvicorn app.main:app --reload
```

API docs: http://127.0.0.1:8000/docs

### 2. Frontend

```powershell
cd frontend
npm install
npm run dev
```

Open http://localhost:5173. The Vite dev server proxies `/api` to the backend.

### 3. Production-style single app

```powershell
cd frontend
npm run build
# backend now serves frontend/dist automatically at http://127.0.0.1:8000/
```

### 4. Demo without an API key

```powershell
cd backend
python -m scripts.seed_demo
```

This creates a synthetic universe (18 teams, 5 demo competitions, ~900 historical
matches with odds, 180 days of settled selections), runs today's pipeline and
generates the three accumulator bands. Then in the UI use
**Settings → Data tools → Simulate results & settle** to settle the day and watch
the tracking update. Demo data is clearly synthetic and is only for exercising the
app.

## Daily workflow with your API key

1. Set `API_FOOTBALL_KEY` in `backend/.env` (direct host is the default:
   `https://v3.football.api-sports.io`).
2. `POST /api/data/sync` (or the pipeline button) imports fixtures, odds and results.
3. `POST /api/pipeline/run` generates predictions and selections for the day.
4. `POST /api/accumulators/generate` builds one ticket per band where validated
   legs exist.
5. `POST /api/settle` (or the automatic sweep) grades legs and tickets after matches.
6. `ENABLE_SCHEDULER=true` runs the whole cycle automatically in CAT.

## Key API endpoints

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/api/health` | App/API/demo status |
| GET | `/api/summary` | Dashboard aggregates for a day |
| GET | `/api/fixtures?day=YYYY-MM-DD` | Daily fixtures |
| GET | `/api/selections?day=&tier=&market=` | Market selections with full probability audit |
| GET | `/api/accumulators?day=` | The three daily bands |
| GET | `/api/tickets?band=` | Permanent ticket history |
| GET | `/api/performance` | ROI, hit rate, drawdown, equity |
| GET | `/api/calibration?market=` | Calibration report |
| POST | `/api/pipeline/run` | Run model + selection |
| POST | `/api/accumulators/generate` | Generate daily bands |
| POST | `/api/settle` | Settle results |
| POST | `/api/backtest` | Walk-forward backtest |
| POST | `/api/demo/seed` | Seed the demo universe |
| POST | `/api/demo/simulate` | Finish demo fixtures and settle |
| GET/PUT | `/api/settings` | Editable thresholds |

## Project layout

```
backend/
  app/
    api/routes.py          HTTP API
    models/entities.py     Database schema
    services/
      goal_model.py        Elo + strengths + Dixon-Coles score matrix
      markets.py           Market catalogue and settlement rules
      calibration.py       Isotonic calibration and metrics
      value.py             Edge, EV, Kelly and tier gates
      selection.py         Daily pipeline
      accumulator.py       Daily accumulator centre
      settlement.py        Leg/ticket settlement and ledger
      performance.py       ROI, hit rate, drawdown, calibration
      backtest.py          Walk-forward backtesting
      api_football.py      API-Football Pro client + bet mapping
      ingestion.py         Warehouse upserts
      scheduler.py         CAT automation
      demo.py              Synthetic demo universe
  tests/                   Math and end-to-end tests
frontend/
  src/views/               Dashboard, Fixtures, Market Selection, Accumulators,
                           Performance, Ticket History, Models, Settings
docs/
  ARCHITECTURE.md          Consolidation decisions and design
```

## Tests

```powershell
cd backend
python -m pytest -q
```

Current status: 30 tests covering the score matrix, market coherence, settlement
rules, value/tier gating, calibration, accumulator bands and diversity, bankroll
ledger, API bet mapping and an end-to-end demo pipeline.

## Configuration

Everything is env-driven; see `backend/.env.example`. Thresholds can also be
edited live in the Settings screen (persisted as database overrides).

Important settings:

| Variable | Default | Meaning |
| --- | --- | --- |
| `API_FOOTBALL_KEY` | - | Your Pro key, server-side only |
| `DATABASE_URL` | SQLite | Use `postgresql+psycopg://...` in production |
| `ENABLE_SCHEDULER` | `false` | Turn on the daily CAT workflow |
| `MIN_EDGE` | `0.03` | Minimum probability edge |
| `EV_THRESHOLD` | `0.03` | Minimum expected value |
| `TIER_*` | see `.env.example` | Tier A/B validation gates |
| `ACCA_BANDS` | `3.00-5.00,5.00-10.00,10.00-` | Odds bands |
| `ACCA_MAX_LEGS_PER_LEAGUE` | `2` | Concentration control |

## Limitations and roadmap

- **Validation before real money** - the intended path is historical backtesting,
  then 60-90 days of forward paper trading, then a production-readiness decision.
- **Model championship** - Poisson vs Dixon-Coles vs Elo vs Bayesian vs xG vs
  ensemble is scaffolded and the backtester ranks them; xG, Bayesian and ensemble
  variants are next.
- **CLV tracking** - odds snapshots (opening/closing) are stored, so closing-line
  value reporting is the next analytics addition.
- **RL betting agent / multivariate Kelly** - the staking layer is fractional
  Kelly-ready; the RL agent is deliberately not included yet (it needs far more
  validated data than exists on day one).
- **Postgres + Celery/Redis** - supported by configuration and the schema; a
  multi-worker deployment is the next infrastructure step.

## Disclaimer

This software is for research and decision support. It is not financial advice.
Betting involves risk of loss: never stake money you cannot afford to lose, and
check the laws that apply where you live.
