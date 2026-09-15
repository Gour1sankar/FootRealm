"""APScheduler job for T-15min kickoff reminders — CLAUDE.md §3: "APScheduler
job for T-15min kickoff reminders (from `match.scheduled`)"."""
from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone

from apscheduler.schedulers.asyncio import AsyncIOScheduler

from app.notification.config import settings
from app.notification.notify import create_notification

logger = logging.getLogger(__name__)

scheduler = AsyncIOScheduler()


async def _fire_kickoff_reminder(match_id: str, home_team: str, away_team: str) -> None:
    await create_notification(
        user_id=None,
        notif_type="match.kickoff_reminder",
        payload={"match_id": match_id, "home_team": home_team, "away_team": away_team},
    )


def schedule_kickoff_reminder(match_id: str, home_team: str, away_team: str, kickoff_time: datetime) -> None:
    run_date = kickoff_time - timedelta(minutes=settings.kickoff_reminder_minutes)
    now = datetime.now(timezone.utc)

    if run_date <= now:
        # The T-15 mark has already passed by the time we heard about this
        # match (e.g. the mock provider's kickoff is only ~5s away, not
        # 15 minutes) — fire immediately rather than silently dropping it.
        run_date = now

    scheduler.add_job(
        _fire_kickoff_reminder,
        "date",
        run_date=run_date,
        args=[match_id, home_team, away_team],
        id=f"kickoff-reminder-{match_id}",
        replace_existing=True,
        misfire_grace_time=None,
    )
    logger.info("Scheduled kickoff reminder for match %s at %s", match_id, run_date)
