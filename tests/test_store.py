from __future__ import annotations

from gachon_mcp.auth import store


def test_session_roundtrip(memory_keyring) -> None:
    assert store.load_session() is None
    store.save_session("test-cookie")
    assert store.load_session() == "test-cookie"
    assert ("gachon-mcp", "moodle-session") in memory_keyring.store


def test_ical_roundtrip() -> None:
    assert store.load_ical_url() is None
    store.save_ical_url("https://cyber.gachon.ac.kr/calendar/export_execute.php?authtoken=fake")
    assert store.load_ical_url() is not None


def test_clear_removes_both_and_is_idempotent() -> None:
    store.save_session("test-cookie")
    store.save_ical_url("https://example.invalid/ical")
    store.clear()
    assert store.load_session() is None
    assert store.load_ical_url() is None
    store.clear()  # 없어도 오류 없음
