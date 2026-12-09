from datetime import UTC, datetime

def h(now=lambda: datetime.now(UTC)):
    return now()
