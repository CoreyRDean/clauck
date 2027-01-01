"""Pure five-field cron rules. No scheduling, persistence or execution."""

from datetime import date, datetime, timezone
from math import isfinite
from typing import NamedTuple
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


_MONTHS = dict(zip('JAN FEB MAR APR MAY JUN JUL AUG SEP OCT NOV DEC'.split(), range(1, 13)))
_DAYS = dict(zip('SUN MON TUE WED THU FRI SAT'.split(), range(7)))
_UTC = timezone.utc


class _Rule(NamedTuple):
    minutes: frozenset
    hours: frozenset
    days: frozenset
    months: frozenset
    weekdays: frozenset
    day_star: bool
    weekday_star: bool


def _number(text, low, high, names):
    if text in names:
        return names[text]
    if not text.isascii() or not text.isdecimal():
        raise ValueError('invalid cron value: %r' % text)
    value = int(text)
    if not low <= value <= high:
        raise ValueError('cron value outside %d-%d: %s' % (low, high, text))
    return value


def _field(text, low, high, names=None):
    names = names or {}
    values = set()
    for item in text.split(','):
        base, slash, stride = item.partition('/')
        step = _number(stride, 1, high - low + 1, {}) if slash else 1
        if base == '*':
            start, end = low, high
        else:
            left, dash, right = base.partition('-')
            start = _number(left, low, high, names)
            if dash:
                end = _number(right, low, high, names)
            else:
                end = high if slash else start
            if end < start:
                raise ValueError('descending cron range: %s' % base)
        values.update(range(start, end + 1, step))
    return frozenset(values)


def parse(cron):
    """Validate and compile minute, hour, day, month and weekday fields."""
    if isinstance(cron, _Rule):
        return cron
    if not isinstance(cron, str) or len(cron) > 4096 or not cron.isascii():
        raise ValueError('cron must be an ASCII string of at most 4096 characters')
    fields = cron.upper().split()
    if len(fields) != 5:
        raise ValueError('cron requires exactly five fields')
    minute, hour, day, month, weekday = fields
    return _Rule(
        _field(minute, 0, 59),
        _field(hour, 0, 23),
        _field(day, 1, 31),
        _field(month, 1, 12, _MONTHS),
        frozenset(n % 7 for n in _field(weekday, 0, 7, _DAYS)),
        day.startswith('*'),
        weekday.startswith('*'),
    )


def _date_matches(rule, local):
    if local.month not in rule.months:
        return False
    day = local.day in rule.days
    weekday = (local.weekday() + 1) % 7 in rule.weekdays
    if rule.day_star or rule.weekday_star:
        return day and weekday
    return day or weekday


def _valid_local(local):
    # A UTC round trip rejects nonexistent wall times. Keep the first fold.
    restored = local.astimezone(_UTC).astimezone(local.tzinfo)
    return restored == local and restored.fold == 0


def matches(cron, local_aware_datetime):
    """Match a local minute, ignoring seconds and rejecting gaps or second folds."""
    rule = parse(cron)
    local = local_aware_datetime
    if not isinstance(local, datetime) or local.utcoffset() is None:
        raise ValueError('an aware local datetime is required')
    return (
        local.minute in rule.minutes
        and local.hour in rule.hours
        and _date_matches(rule, local)
        and _valid_local(local)
    )


def _zone(name):
    if not isinstance(name, str) or not name:
        raise ValueError('timezone must be a nonempty IANA name')
    if name == 'UTC':
        return _UTC
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError, OSError) as exc:
        raise ValueError('unknown or invalid IANA timezone') from exc


def occurrences(cron, after_epoch_seconds, timezone_iana_string='UTC', count=5):
    """Return the next count integer UTC timestamps strictly after the input.

    Search calendar dates rather than elapsed minutes. A repeated wall minute
    occurs only at its earlier instant; nonexistent wall minutes are skipped.
    """
    rule = parse(cron)
    if type(count) is not int or not 1 <= count <= 20:
        raise ValueError('count must be an integer from 1 to 20')
    after = after_epoch_seconds
    if type(after) not in (int, float) or (type(after) is float and not isfinite(after)):
        raise ValueError('after_epoch_seconds must be a finite number')
    zone = _zone(timezone_iana_string)
    try:
        first = datetime.fromtimestamp(after, _UTC).astimezone(zone).date()
    except (OverflowError, OSError, ValueError) as exc:
        raise ValueError('timestamp outside supported datetime range') from exc

    hours = sorted(rule.hours)
    minutes = sorted(rule.minutes)
    result = []
    # One Gregorian cycle covers all calendar patterns, including leap days.
    last = min(date.max.toordinal(), first.toordinal() + 146097)
    for ordinal in range(first.toordinal(), last + 1):
        current = date.fromordinal(ordinal)
        if not _date_matches(rule, current):
            continue
        for hour in hours:
            for minute in minutes:
                local = datetime(current.year, current.month, current.day,
                                 hour, minute, tzinfo=zone, fold=0)
                try:
                    if not _valid_local(local):
                        continue
                    epoch = int(local.timestamp())
                except (OverflowError, OSError, ValueError) as exc:
                    raise ValueError('occurrence outside supported datetime range') from exc
                if epoch > after:
                    result.append(epoch)
                    if len(result) == count:
                        return result
    raise ValueError('not enough valid occurrences within the supported date range')


def latest(cron, after, now, timezone_iana_string='UTC'):
    """Return the newest eligible instant in (after, now], including across DST."""
    rule = parse(cron)
    zone = _zone(timezone_iana_string)
    if type(after) is not int or type(now) is not int:
        raise ValueError('Use integer UTC timestamps')
    if now <= after:
        return None
    try:
        start = datetime.fromtimestamp(after, zone)
        end = datetime.fromtimestamp(now, zone)
    except (OverflowError, ValueError, OSError) as exc:
        raise ValueError('Timestamp outside the supported range') from exc
    # Search in reverse so that long periods offline do not replay every minute.
    # A backward transition can cross midnight. During the second fold,
    # include dates reached under the earlier offset, then check UTC bounds.
    upper = end
    if end.fold:
        upper = end + (end.replace(fold=0).utcoffset() - end.utcoffset())
    for day in range(upper.toordinal(), start.toordinal() - 1, -1):
        current = date.fromordinal(day)
        if not _date_matches(rule, current):
            continue
        for hour in sorted(rule.hours, reverse=True):
            if current == upper.date() and hour > upper.hour:
                continue
            for minute in sorted(rule.minutes, reverse=True):
                local = datetime(current.year, current.month, current.day, hour, minute, tzinfo=zone)
                if _valid_local(local):
                    stamp = int(local.timestamp())
                    if stamp <= now:
                        return stamp if stamp > after else None
    return None
