"""Pure recurrence calculations. No SQL, threads, IO or job execution."""
from calendar import monthrange
from datetime import UTC, date, datetime, time, timedelta

WINDOW = timedelta(minutes=5)  # Preserve the existing business recovery window.


def builder_candidate(schedule, day, zone):
    start = schedule.get('startDateTime')
    if start is None or day < start.date():
        return None
    frequency = str(schedule.get('ScheduleType', '')).strip().upper()
    weekday = str(schedule.get('ScheduleWeek', '')).strip()
    selected = (int(weekday) - 1) % 7 if weekday in {'0','1','2','3','4','5','6'} else start.weekday()
    monthly = str(schedule.get('MonthlyDate', '')).strip()
    month_day = int(monthly) if monthly.isdecimal() and int(monthly) > 0 else start.day
    hour, minute, session = (str(schedule.get(k, '')).strip() for k in ('schedule_hr','schedule_min','schedules_session'))
    at = start.time()
    if hour.isdecimal() and 1 <= int(hour) <= 12 and minute.isdecimal() and int(minute) < 60 and session.upper() in {'AM','PM'}:
        at = time(int(hour) % 12 + (12 if session.upper() == 'PM' else 0), int(minute))
    first = start.date() + timedelta(days=(selected - start.weekday()) % 7)
    matches = (frequency == 'D' or frequency == 'W' and day.weekday() == selected or
               frequency == 'B' and day.weekday() == selected and (day - first).days % 14 == 0 or
               frequency in {'M','MD'} and day.day == min(month_day, monthrange(day.year, day.month)[1]))
    if not matches:
        return None
    candidate = datetime.combine(day, at, tzinfo=zone)
    utc = candidate.astimezone(UTC)
    if utc.astimezone(zone).replace(tzinfo=None) != candidate.replace(tzinfo=None):
        return None
    return utc


def builder_slot(schedule, now):
    for day in (now.date(), now.date() - timedelta(days=1)):
        candidate = builder_candidate(schedule, day, now.tzinfo)
        if candidate is not None and timedelta(0) <= now.astimezone(UTC) - candidate < WINDOW:
            return candidate
    return None


def next_builder_slot(schedule, now):
    if schedule.get('startDateTime') is None:
        return None
    first_day = max(now.date(), schedule['startDateTime'].date())
    for offset in range(370):
        candidate = builder_candidate(schedule, first_day + timedelta(days=offset), now.tzinfo)
        if candidate is not None and candidate > now.astimezone(UTC):
            return candidate
    return None


def audit_candidate(frequency, day, zone, settings):
    configured_time = settings.process_validator_schedule_time or ('14:00' if frequency == 'D' else None)
    if configured_time is None:
        raise ValueError('Configure an explicit execution time for non-daily Process Validator schedules.')
    try:
        hour, minute = map(int, configured_time.split(':'))
        at = time(hour, minute)
    except (ValueError, TypeError):
        raise ValueError('Configure Process Validator schedule time as HH:MM.') from None
    anchor = None
    if frequency == 'B':
        if not settings.process_validator_biweekly_anchor:
            raise ValueError('Biweekly Process Validator scheduling requires an explicit Monday anchor date.')
        anchor = date.fromisoformat(settings.process_validator_biweekly_anchor)
        if anchor.weekday() != 0:
            raise ValueError('Biweekly Process Validator anchor must be a Monday.')
    if frequency not in {'D','W','B','M','Q','A'}:
        raise ValueError('Unsupported Process Validator frequency.')
    matches = (frequency == 'D' or frequency == 'W' and day.weekday() == 0 or
               frequency == 'B' and day >= anchor and (day-anchor).days % 14 == 0 or
               frequency == 'M' and day.day == 1 or
               frequency == 'Q' and day.day == 1 and day.month in {1,4,7,10} or
               frequency == 'A' and day.day == 1 and day.month == 1)
    if not matches:
        return None
    candidate = datetime.combine(day, at, tzinfo=zone)
    utc = candidate.astimezone(UTC)
    return utc if utc.astimezone(zone).replace(tzinfo=None) == candidate.replace(tzinfo=None) else None


def audit_slot(frequency, now, settings):
    for day in (now.date(), now.date() - timedelta(days=1)):
        candidate = audit_candidate(frequency, day, now.tzinfo, settings)
        if candidate is not None and timedelta(0) <= now.astimezone(UTC) - candidate < WINDOW:
            return candidate
    return None


def next_audit_slot(frequency, now, settings):
    for offset in range(370):
        candidate = audit_candidate(frequency, now.date() + timedelta(days=offset), now.tzinfo, settings)
        if candidate is not None and candidate > now.astimezone(UTC):
            return candidate
    return None
