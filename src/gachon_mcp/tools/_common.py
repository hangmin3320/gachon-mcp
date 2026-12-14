"""도구 공용 도우미 (계약 파일).

모든 도구는 이렇게 쓴다::

    from mcp.server.mcpserver import MCPServer

    from gachon_mcp.tools._common import client, gachon_tool

    def register(mcp: MCPServer) -> None:
        @mcp.tool()
        @gachon_tool
        async def list_courses() -> list[Course]:
            async with client() as c:
                html = await c.get_html("/local/ubion/user/")
            return parsers.courses.parse_my_courses(html)

`@mcp.tool()`가 바깥, `@gachon_tool`이 안쪽이다.
"""

from __future__ import annotations

import functools
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from typing import Any, ParamSpec, TypeVar

from mcp.server.mcpserver.exceptions import ToolError
from pydantic import BaseModel

from gachon_mcp.errors import GachonError
from gachon_mcp.http import CyberCampusClient
from gachon_mcp.privacy import scrub_obj

P = ParamSpec("P")
R = TypeVar("R")


def gachon_tool(fn: Callable[P, Awaitable[R]]) -> Callable[P, Awaitable[R]]:
    """async 도구용 데코레이터.

    - GachonError는 `user_message`를 담은 ToolError로 바꿔 MCP 클라이언트에 전달한다
      (클라이언트는 is_error=True와 이 문장을 받는다). 원래 예외의 세부 내용은 넘기지 않는다.
    - 정상 반환값은 `privacy.scrub_obj`를 거친다. pydantic 모델은 같은 모델 타입으로 다시 만들어
      반환 타입(출력 스키마)을 유지한다.
    """

    @functools.wraps(fn)
    async def wrapper(*args: P.args, **kwargs: P.kwargs) -> R:
        try:
            result = await fn(*args, **kwargs)
        except GachonError as exc:
            raise ToolError(exc.user_message) from None
        scrubbed: Any = scrub_obj(result)
        if isinstance(result, BaseModel):
            scrubbed = type(result).model_validate(scrubbed)
        return scrubbed

    return wrapper


@asynccontextmanager
async def client() -> AsyncIterator[CyberCampusClient]:
    """도구마다 클라이언트를 여는 표준 방법. 키체인의 세션을 쓰고, 없으면 NotLoggedInError."""
    async with CyberCampusClient() as c:
        yield c
