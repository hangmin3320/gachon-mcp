from __future__ import annotations

import pytest
from pydantic import BaseModel

from gachon_mcp.privacy import scrub, scrub_obj


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("연락처 010-1234-5678", "연락처 [전화번호]"),
        ("01012345678", "[전화번호]"),
        ("011 123 4567", "[전화번호]"),
        ("접속 IP 192.168.0.12 에서", "접속 IP [IP] 에서"),
        ("10.0.0.1,172.16.1.1", "[IP],[IP]"),
        ("마감 2026-12-08 22:00", "마감 2026-12-08 22:00"),
        ("버전 1.2.3", "버전 1.2.3"),
        ("999.1.1.1", "999.1.1.1"),
        ("학수번호 12345_01", "학수번호 12345_01"),
    ],
)
def test_scrub(raw: str, expected: str) -> None:
    assert scrub(raw) == expected


class Item(BaseModel):
    title: str
    note: str | None = None
    count: int = 0


def test_scrub_obj_recursive() -> None:
    data = {
        "a": ["010-1111-2222", ("1.2.3.4", 5)],
        "b": Item(title="ip 8.8.8.8", note="010 1111 2222", count=3),
        "c": None,
        "d": 1.5,
    }
    assert scrub_obj(data) == {
        "a": ["[전화번호]", ("[IP]", 5)],
        "b": {"title": "ip [IP]", "note": "[전화번호]", "count": 3},
        "c": None,
        "d": 1.5,
    }
