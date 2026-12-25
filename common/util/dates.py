from datetime import datetime

TEN_MINS = 600
ONE_HOUR = 3600
TWO_HOURS = 7200
ONE_DAY = 86400


def fuzzy(event, base=None, date_format=None):
    if not base:
        base = datetime.now()

    if date_format:
        event = datetime.strptime(event, date_format)
    elif isinstance(event, str):
        event = datetime.fromtimestamp(int(event))
    elif isinstance(event, int):
        event = datetime.fromtimestamp(event)
    elif not isinstance(event, datetime):
        raise Exception(
            f"Cannot convert object `{event}` to fuzzy date string")

    delta = base - event

    if delta.days == 0:
        if delta.seconds < 60:
            return f"{delta.seconds} seconds ago"

        elif delta.seconds < 120:
            return f"1 min and {delta.seconds - 60} secs ago"

        elif delta.seconds < TEN_MINS:
            return f"{delta.seconds // 60} mins and {delta.seconds % 60} secs ago"

        elif delta.seconds < ONE_HOUR:
            return f"{delta.seconds // 60} minutes ago"

        elif delta.seconds < TWO_HOURS:
            return f"1 hour and {delta.seconds % ONE_HOUR // 60} mins ago"

        return f"over {delta.seconds // ONE_HOUR} hours ago"

    elif delta.days < 2:
        return "over a day ago"

    elif delta.days < 7:
        return f"over {delta.days} days ago"

    return f"{event:%b} {event.day}, {event.year}"
