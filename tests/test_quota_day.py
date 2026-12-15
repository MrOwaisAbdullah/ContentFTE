"""PIPE-13: the runner's daily quota books follow the provider's day (midnight Pacific), not local time."""
from datetime import datetime, timezone

from blog_agent.custom_runner import _usage_row_quota_day, quota_day


def test_quota_day_is_pacific():
    # 06:00 UTC on Jan 2 is still Jan 1 in California (PST, UTC-8)
    assert quota_day(datetime(2026, 1, 2, 6, 0, tzinfo=timezone.utc)) == "2026-01-01"
    assert quota_day(datetime(2026, 1, 2, 9, 0, tzinfo=timezone.utc)) == "2026-01-02"
    # summer: PDT, UTC-7
    assert quota_day(datetime(2026, 7, 2, 6, 59, tzinfo=timezone.utc)) == "2026-07-01"
    assert quota_day(datetime(2026, 7, 2, 7, 0, tzinfo=timezone.utc)) == "2026-07-02"


def test_usage_log_rows_are_read_as_utc():
    assert _usage_row_quota_day("2026-01-02 06:00:00 UTC") == "2026-01-01"
    assert _usage_row_quota_day("2026-01-02 09:00:00 UTC") == "2026-01-02"
    assert _usage_row_quota_day("garbage") == ""
