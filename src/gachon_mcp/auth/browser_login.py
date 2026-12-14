"""브라우저 로그인 (담당: B1 auth 워커).

사용자가 Playwright로 연 브라우저에서 직접 로그인하면 `MoodleSession` 쿠키를 받아
`store.save_session()`으로 키체인에 저장한다. 비밀번호는 받지 않는다.
"""

from __future__ import annotations


async def interactive_login(timeout_s: float = 300) -> None:
    raise NotImplementedError("B1")
