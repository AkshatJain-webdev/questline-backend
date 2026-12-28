from datetime import date, datetime, timedelta

from app.models.work_session import WorkSession, WorkSessionOutcome

DAYS = 7


# The last 7 local days, oldest first: whether any session that day ended done or partial.
def worked_days(
    work_sessions: list[WorkSession], now: datetime, utc_offset_minutes: int
) -> list[tuple[date, bool]]:
    offset = timedelta(minutes=utc_offset_minutes)
    worked_dates = {
        (work_session.logged_at + offset).date()
        for work_session in work_sessions
        if work_session.logged_at is not None
        and work_session.outcome in (WorkSessionOutcome.DONE, WorkSessionOutcome.PARTIAL)
    }
    today = (now + offset).date()
    days = [today - timedelta(days=days_back) for days_back in range(DAYS - 1, -1, -1)]
    return [(day, day in worked_dates) for day in days]
