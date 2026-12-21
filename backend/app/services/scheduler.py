"""Daily automation in Malawi time (CAT).

05:00  data sync + settle previous tickets
06:00  fixture discovery
07:00  probability generation + market selection
08:00  odds refresh + re-selection
08:30  daily accumulator generation for all three bands
every 10 min  live settlement sweep
"""

from __future__ import annotations

import logging
from datetime import timedelta

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.interval import IntervalTrigger

from app.config import cat_today, settings
from app.database import SessionLocal

logger = logging.getLogger(__name__)


def _provider(db):
    from app.services.api_football import build_provider

    return build_provider(db)


def job_sync_and_settle() -> None:
    from app.services.ingestion import sync_results
    from app.services.settlement import settle_all_pending

    db = SessionLocal()
    try:
        provider = _provider(db)
        if provider is not None:
            sync_results(db, provider, cat_today() - timedelta(days=1))
        settle_all_pending(db)
    except Exception:  # noqa: BLE001 - a failed job must not kill the scheduler
        logger.exception("sync/settle job failed")
    finally:
        db.close()


def job_fixtures() -> None:
    from app.services.ingestion import sync_fixtures

    db = SessionLocal()
    try:
        provider = _provider(db)
        if provider is None:
            return
        day = cat_today()
        sync_fixtures(db, provider, day)
        sync_fixtures(db, provider, day + timedelta(days=1))
    except Exception:  # noqa: BLE001
        logger.exception("fixture sync job failed")
    finally:
        db.close()


def job_pipeline() -> None:
    from app.services.selection import run_daily_pipeline

    db = SessionLocal()
    try:
        run_daily_pipeline(db, cat_today(), provider=_provider(db))
    except Exception:  # noqa: BLE001
        logger.exception("selection pipeline failed")
    finally:
        db.close()


def job_accumulators() -> None:
    from app.services.accumulator import generate_daily_tickets

    db = SessionLocal()
    try:
        generate_daily_tickets(db, cat_today())
    except Exception:  # noqa: BLE001
        logger.exception("accumulator generation failed")
    finally:
        db.close()


def job_settlement() -> None:
    from app.services.settlement import settle_all_pending

    db = SessionLocal()
    try:
        settle_all_pending(db)
    except Exception:  # noqa: BLE001
        logger.exception("settlement sweep failed")
    finally:
        db.close()


def build_scheduler() -> BackgroundScheduler:
    scheduler = BackgroundScheduler(timezone=settings.timezone_info)
    scheduler.add_job(job_sync_and_settle, CronTrigger(hour=5, minute=0), id="sync_and_settle")
    scheduler.add_job(job_fixtures, CronTrigger(hour=6, minute=0), id="fixtures")
    scheduler.add_job(job_pipeline, CronTrigger(hour=7, minute=0), id="pipeline")
    scheduler.add_job(job_pipeline, CronTrigger(hour=8, minute=0), id="pipeline_refresh")
    scheduler.add_job(job_accumulators, CronTrigger(hour=8, minute=30), id="accumulators")
    scheduler.add_job(job_settlement, IntervalTrigger(minutes=10), id="settlement_sweep")
    return scheduler


def start_scheduler() -> BackgroundScheduler | None:
    if not settings.enable_scheduler:
        return None
    scheduler = build_scheduler()
    scheduler.start()
    logger.info("Scheduler started with %d jobs (CAT)", len(scheduler.get_jobs()))
    return scheduler
