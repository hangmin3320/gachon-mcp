# 0002. Python과 MCP Python SDK v2로 구현한다

- 상태: Accepted
- 날짜: 2026-12-14
- 근거: `docs/decisions/0001-lecture-material-content.md`, `docs/research/2026-12-14-site-structure.md` §8, §10

## 배경

- 수집 경로는 세션 쿠키로 서버가 그린 HTML을 받아 파싱하는 것이다. 마감은 iCal로 보완한다(조사 §8).
- ADR 0001에 따라 PDF, PPTX, DOCX 강의자료를 사용자 PC에서 텍스트로 바꿔야 한다. 이 일을 하는 라이브러리는 Python 쪽이 가장 성숙하다.
- 사용자는 Python에 익숙하다. 기능별 워커를 병렬로 붙이므로 공용 계약을 단순하게 유지해야 한다.
- 서버는 로컬 stdio MCP 서버다(AGENTS.md §3-1). Claude Desktop, Claude Code, Cursor 같은 stdio MCP 클라이언트를 모두 지원해야 한다.

## 결정

| 영역 | 선택 | 라이선스 |
|---|---|---|
| 언어 | Python 3.11 이상 (개발 기본 3.12) | — |
| 패키지·환경 관리 | uv (`uv.lock` 커밋, CI는 `uv sync --locked`) | — |
| MCP | **MCP Python SDK v2 (`mcp>=2.3,<3`)의 `MCPServer`**, stdio 전송 | MIT |
| HTTP | httpx (비동기, GET 전용 래퍼 `http.py`) | BSD-3-Clause |
| HTML 파싱 | selectolax (lexbor 백엔드만) | MIT |
| 데이터 모델 | pydantic v2 | MIT |
| 비밀정보 저장 | keyring (OS 키체인) | MIT |
| 브라우저 로그인 | Playwright (사용자가 직접 로그인, 비밀번호를 받지 않음) | Apache-2.0 |
| 캐시 경로 | platformdirs | MIT |
| iCal | icalendar | BSD-2-Clause |
| 문서 추출 | pypdfium2(PDF), python-pptx, python-docx | BSD-3-Clause·Apache-2.0, MIT, MIT |
| 개발 도구 | pytest, pytest-asyncio, respx, ruff, pyright | MIT·Apache 계열 |

- **MCP SDK 버전:** 2.x에서 `FastMCP`가 `MCPServer`로 이름이 바뀌었다(`from mcp.server.mcpserver import MCPServer`, 오류는 `mcp.server.mcpserver.exceptions.ToolError`). 새 프로젝트이므로 1.x에 고정하지 않고 v2로 시작한다.
- **selectolax:** 1.0부터 `selectolax.parser`(Modest)는 import만 해도 오류가 난다. `selectolax.lexbor`만 쓴다.
- **라이선스 기준:** 런타임 의존성은 MIT, BSD, Apache 계열만 쓴다. AGPL·GPL 라이선스 라이브러리(예: PyMuPDF)는 쓰지 않는다. pypdfium2는 바이너리에 PDFium(BSD-3-Clause, Apache-2.0)과 그 의존 라이브러리의 라이선스 고지를 함께 담고 있다. 모두 허용 계열이라 문제가 없다.
- **배포:** 공개 후 `uvx gachon-mcp`로 실행하게 한다. MCP 클라이언트 설정에는 `uvx gachon-mcp`(또는 `uvx gachon-mcp serve`)만 적으면 된다. 공개 전까지는 저장소에서 `uv run gachon-mcp`로 실행한다.

## 결과

- 좋은 점: 문서 추출, HTML 파싱, 키체인, 브라우저 자동화를 모두 한 언어로 처리한다. `uvx`로 별도 설치 없이 실행할 수 있다.
- 감수할 점: Playwright는 브라우저 바이너리 설치(`playwright install chromium`)가 따로 필요하다. 로그인 기능(B1)에서 안내한다.
- 감수할 점: MCP SDK v2는 메이저 버전이 바뀐 지 얼마 되지 않았다. API가 바뀌면 `server.py`와 `tools/_common.py`만 고치도록 계약을 이 두 파일에 모았다.
