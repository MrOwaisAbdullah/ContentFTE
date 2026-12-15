"""PIPE-15: a Sheets keyword claim expires instead of burning the topic when a run dies."""
from datetime import datetime, timedelta, timezone


def test_claim_value_round_trips_and_expires(monkeypatch):
    from tools import sheet_tool as st
    monkeypatch.setenv("KEYWORD_CLAIM_TTL_HOURS", "6")
    t0 = datetime(2026, 12, 1, 10, 0, tzinfo=timezone.utc)
    v = st._sheet_claim_value(t0)
    assert v == "claimed 2026-12-01T10:00:00Z"
    assert st._sheet_claim_expired(v.lower(), now=t0 + timedelta(hours=5)) is False
    assert st._sheet_claim_expired(v.lower(), now=t0 + timedelta(hours=6)) is True
    assert st._sheet_claim_expired("claimed", now=t0) is True               # no timestamp: cannot prove it is live
    assert st._sheet_claim_expired("used", now=t0) is False
    assert st._sheet_claim_expired("available", now=t0) is False


class _Sheet:
    def __init__(self, rows):
        self.header = ["Topic/YT Transcript", "Primary Keyword", "Secondary Keywords", "Status"]
        self.rows = rows
        self.row_count = len(rows) + 1
        self.writes = []

    def get_all_records(self):
        return [dict(zip(self.header, r)) for r in self.rows]

    def row_values(self, i):
        return self.header if i == 1 else self.rows[i - 2]

    def update_cell(self, r, c, v):
        self.writes.append((r, c, v))
        self.rows[r - 2][c - 1] = v

    def cell(self, r, c):
        class _C:
            value = self.rows[r - 2][c - 1]
        return _C()


def test_a_stale_claim_is_reclaimed_and_success_marks_it_used(monkeypatch):
    from tools import sheet_tool as st
    old = "claimed 2020-01-01T00:00:00Z"
    sheet = _Sheet([["dead run topic", "", "", old], ["fresh", "", "", "available"]])

    class _Client:
        def open(self, name):
            class _Book:
                sheet1 = sheet
            return _Book()

    monkeypatch.setattr(st, "get_gspread_client", lambda: _Client())
    monkeypatch.setattr(st, "sheets_enabled", lambda: True)
    monkeypatch.setattr(st, "_sheets_disabled_error", lambda: None)
    st.clear_keyword_claim()
    got = st.claim_keyword()
    assert got["selected_keyword"] == "dead run topic"
    assert sheet.rows[0][3].startswith("claimed ") and sheet.rows[0][3] != old
    assert st.confirm_keyword_claim() is True
    assert sheet.rows[0][3] == "used"
    assert st.keyword_claim_keywords()["subject"] == ""
