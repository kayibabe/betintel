"""Walk-forward backtest.

Usage (from backend/):
    python -m scripts.backtest [dixon_coles|poisson] [window_days]
"""

from __future__ import annotations

import json
import sys

from app.database import SessionLocal, init_db
from app.services.backtest import walk_forward


def main(argv: list[str]) -> int:
    variant = argv[1] if len(argv) > 1 else "dixon_coles"
    window = int(argv[2]) if len(argv) > 2 else 14
    init_db()
    db = SessionLocal()
    try:
        report = walk_forward(db, window_days=window, variant=variant)
        markets = report.pop("markets", {})
        print(json.dumps(report, indent=2))
        for market, metrics in sorted(markets.items(), key=lambda item: item[1].get("brier") or 9):
            print(
                f"{market:16s} n={metrics['sample']:5d} brier={metrics['brier']:.4f} "
                f"logloss={metrics['log_loss']:.4f} ece={metrics['ece']:.4f} "
                f"roi={metrics['roi'] if metrics['roi'] is None else round(metrics['roi'], 4)}"
            )
    finally:
        db.close()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
