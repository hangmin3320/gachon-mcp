"""인증 도구 (담당: B1 auth 워커).

- login: 브라우저를 열어 사용자가 직접 로그인하고 세션을 키체인에 저장한다.
- auth_status: 세션과 iCal URL 저장 여부, 세션 유효 여부를 알려 준다(값은 내보내지 않는다).
- logout 도구는 만들지 않는다(CLI `gachon-mcp logout`에만 있다).
"""

from __future__ import annotations

from mcp.server.mcpserver import MCPServer
from pydantic import BaseModel

from gachon_mcp.auth import browser_login, store
from gachon_mcp.auth.browser_login import LoginResult
from gachon_mcp.errors import GachonError, NotLoggedInError, SessionExpiredError
from gachon_mcp.tools._common import client, gachon_tool


class AuthStatus(BaseModel):
    session_saved: bool
    session_valid: bool | None  # None: 저장된 세션이 없거나 확인하지 못함
    ical_saved: bool
    message: str


async def check_auth_status() -> AuthStatus:
    ical_saved = store.load_ical_url() is not None
    try:
        async with client() as c:
            await c.get_html("/")
    except NotLoggedInError:
        return AuthStatus(
            session_saved=False,
            session_valid=None,
            ical_saved=ical_saved,
            message="저장된 로그인 세션이 없습니다. login 도구를 실행하세요.",
        )
    except SessionExpiredError:
        return AuthStatus(
            session_saved=True,
            session_valid=False,
            ical_saved=ical_saved,
            message="로그인 세션이 만료되었습니다. login 도구를 다시 실행하세요.",
        )
    except GachonError:
        return AuthStatus(
            session_saved=True,
            session_valid=None,
            ical_saved=ical_saved,
            message="세션이 유효한지 확인하지 못했습니다. 잠시 뒤 다시 시도하세요.",
        )
    return AuthStatus(
        session_saved=True,
        session_valid=True,
        ical_saved=ical_saved,
        message="로그인 세션이 유효합니다.",
    )


def register(mcp: MCPServer) -> None:
    @mcp.tool()
    @gachon_tool
    async def login() -> LoginResult:
        """가천대 사이버캠퍼스에 로그인한다. 사용자의 PC에 브라우저 창이 열리면 사용자가 직접
        통합 로그인(SSO)을 해야 한다. 이 도구는 아이디나 비밀번호를 받지 않는다.

        처음 쓸 때, 또는 다른 도구가 "로그인이 필요합니다", "세션이 만료되었습니다" 오류를 낼 때
        실행한다. 사용자가 로그인을 마칠 때까지(최대 5분) 기다리고, 끝나면 세션과 일정(iCal)
        내보내기 URL을 OS 키체인에 저장한다. 실행하기 전에 사용자에게 브라우저 창에서 직접
        로그인해야 한다고 알려 준다.
        """
        return await browser_login.interactive_login()

    @mcp.tool()
    @gachon_tool
    async def auth_status() -> AuthStatus:
        """저장된 로그인 세션이 있는지, 지금도 유효한지, 일정(iCal) 내보내기 URL이 저장돼
        있는지 알려 준다. 쿠키나 URL 값은 내보내지 않는다.

        다른 도구가 실패해 로그인 상태가 의심될 때, 또는 login을 실행할지 판단할 때 쓴다.
        세션 유효성을 확인하려고 사이버캠퍼스 첫 화면을 한 번 요청한다.
        """
        return await check_auth_status()
