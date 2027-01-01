"""Read recent local bridge requests without opening runs or dispatching work."""
from datetime import datetime, timedelta, timezone

import activity_store


_DISPLAY_LIMIT = 50
_STALE_AFTER = timedelta(minutes=15)


def _timestamp(event):
    # The store validates UTC strings. Fractional seconds are optional.
    stamp = event['timestamp'][:-1]
    if '.' in stamp:
        stamp = stamp.ljust(26, '0')
    return datetime.fromisoformat(stamp).replace(tzinfo=timezone.utc)


def _coalesce(records, now):
    """A completion supersedes its start even if a clock change reversed their timestamps."""
    latest = {}
    bindings = {}
    conflicts = set()
    for event in sorted(records, key=_timestamp, reverse=True):
        key = event['session_id'], event['request_id']
        # Compare every observed binding, including fields that a later
        # record omits. Never copy those fields onto the displayed record.
        seen = bindings.setdefault(key, {})
        for field, value in event.items():
            if field == 'timestamp' or (field == 'status' and value == 'started'):
                continue
            if seen.setdefault(field, value) != value:
                conflicts.add(key)
                break
        prior = latest.get(key)
        if prior is None or (prior['status'] == 'started' and event['status'] != 'started'):
            latest[key] = event

    # Do not offer a link or report success for contradictory records.
    for key in conflicts:
        del latest[key]
    events = sorted(latest.values(), key=_timestamp, reverse=True)
    visible = []
    for event in events[:_DISPLAY_LIMIT]:
        if event['status'] == 'started' and not timedelta(0) <= now - _timestamp(event) <= _STALE_AFTER:
            event = dict(event, status='unconfirmed')
        visible.append(event)
    return visible, bool(conflicts), len(events) > _DISPLAY_LIMIT


def snapshot(root):
    """Return recent requests. An unreadable history is different from an empty one."""
    try:
        records, partial = activity_store.read_history(root, limit=500)
    except OSError:
        return dict(events=[], partial=True, truncated=False, error='Activity history is unavailable.')
    events, conflicts, truncated = _coalesce(records, datetime.now(timezone.utc))
    return dict(events=events, partial=conflicts or partial,
                truncated=truncated or len(records) == 500)
