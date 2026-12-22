# AGENTS.md

이 파일은 이 저장소에서 일하는 모든 에이전트(Claude, Codex 등)와 사람 기여자를 위한 프로젝트 관리 컨텍스트다.
작업을 이어받으면 이 파일을 먼저 읽고, 규칙이 바뀌면 이 파일을 같은 변경에서 함께 갱신한다.

## 0. 작업 시작 전 체크리스트 (매번, 파일을 고치기 전에)

사용자가 따로 말하지 않아도 아래 순서를 지킨다. 오타 한 글자를 고칠 때도 마찬가지다.

1. **훅이 켜져 있는지 확인한다:** `git config core.hooksPath`가 `.githooks`가 아니면 `scripts/setup.sh`를 실행한다.
2. **지금 브랜치를 확인한다:** `git branch --show-current`
3. **`main`이나 `develop`이면 파일을 고치기 전에 feature 브랜치로 옮긴다:**
   ```sh
   git switch develop && git pull --ff-only   # remote가 있으면 최신화
   git switch -c feature/<주제>               # 예: feature/board-parser, feature/docs-adr
   ```
4. **이미 feature 브랜치에 있는데 작업 주제가 다르면** `develop`에서 새 feature 브랜치를 만든다. 한 브랜치에 여러 주제를 섞지 않는다.
5. **병합(`develop`/`main`), 푸시, 브랜치 삭제, 릴리스는** 사용자가 요청했을 때만 한다.

`.githooks/pre-commit`이 `main`/`develop` 직접 커밋, git flow 형식이 아닌 브랜치 이름, 민감 데이터 커밋을 막는다.
훅에 막히면 메시지가 알려 주는 대로 고친다. `--no-verify`는 사용자가 명시적으로 승인했을 때만 쓴다.

## 1. 프로젝트 개요

- **무엇:** 가천대학교 사이버캠퍼스(https://cyber.gachon.ac.kr)용 비공식 MCP 서버.
- **목표:** LLM이 사람을 거치지 않고 과목별 공지, 주차별 수업자료(텍스트 공지 포함), 과제·퀴즈 마감 등 학업 컨텍스트를 직접 조회하게 한다.
- **로드맵:** 가천대 전용으로 시작해 오픈소스로 공개한다. 이후 UBION Coursemos를 쓰는 다른 대학으로, 그다음 범용 Moodle로 일반화한다.
- **상태:** Python 구현 시작(병렬 워커). 사전 조사(시장, 약관, 법적 위험)와 사이트 구조 조사를 마쳤고, 스택은 ADR 0002로 정했다. 공용 계약(뼈대)을 먼저 만들고 기능별 워커가 병렬로 붙인다.
- **저장소:** GitHub `hangmin3320/gachon-mcp` (private). 기본 브랜치는 `develop`이고, `main`과 `develop`은 보호 브랜치다.
- **공개 범위:** 학교 측(원격교육운영지원센터, 교수학습개발센터)과 협의하고 MVP를 마칠 때까지 private로 유지한다. 학교 협의는 공개의 **필수 조건**이다. 학교가 외부 AI 서비스의 자동 수집을 금지하는 공지를 냈기 때문이다(`docs/research/2026-12-14-site-structure.md` §9). public으로 바꾸기 전에 히스토리 전체를 비밀정보 스캔한다.

## 2. 대상 시스템 요약

- 사이버캠퍼스는 **Moodle 2.9 + UBION Coursemos v2**다. UBION 자체 모듈과 UI(`ubsweeks`, `ubboard`, `ubfile`, `lxp-*`)가 섞여 있다. 유지보수는 (주)유비온이 위탁받아 한다.
- 로그인: 일반 폼(`/login/index.php`)과 통합 SSO(`sso.gachon.ac.kr`)를 함께 지원한다.
- 화면은 모두 서버가 그린 HTML이다. 최신 Moodle API 함수가 없고, 학생은 웹서비스 토큰을 직접 관리할 수 없다. **수집 경로는 세션 쿠키 + HTML 파싱**으로 하고, 마감 일정은 iCal 내보내기로 보완한다. 모바일 앱 토큰 경로는 쓰지 않는다.
- 공지는 표준 forum이 아니라 UBION 자체 게시판 `mod/ubboard`에 있다. 전체 강좌 공지 모아보기는 `/mod/ubboard/my.php`다.
- iCal 내보내기 URL의 `authtoken`은 세션 없이 동작하는 비밀정보다. 키체인에만 저장하고 로그나 문서에 남기지 않는다.
- 자세한 근거는 `docs/research/`의 조사 문서를 본다.

## 3. 반드시 지킬 설계 원칙

조사 결과에서 나온 원칙이다. 바꾸려면 먼저 사용자와 합의하고 ADR(`docs/decisions/`)로 남긴다.

1. **로컬 전용:** 사용자 PC에서 stdio로 도는 MCP 서버만 만든다. 학생 인증정보를 맡아 대신 접속하는 호스팅형·원격 서버는 만들지 않는다. 같은 구조의 mcp4lms가 대학에 차단돼 종료된 선례가 있다.
2. **읽기 전용:** 과제 제출, 글쓰기, 출석이나 영상 시청 기록 조작 같은 쓰기 동작은 구현하지 않는다. 사이트에는 GET만 보낸다. 예외는 학교 뷰어와 같은 강의자료 다운로드 허용 상태 조회 POST 한 건뿐이다(`docs/decisions/0003-viewer-state-post.md`).
3. **비밀번호를 받지 않는다:** 사용자가 브라우저에서 직접 로그인하고, 세션이나 토큰은 OS 키체인에만 저장한다.
4. **서버 부하 최소화:** 요청 간격과 동시 요청 수를 제한하고 로컬 캐시를 쓴다. 백그라운드 폴링은 기본값을 끈다.
5. **데이터 최소화:** 다른 학생의 개인정보(참여자 목록, 작성자 정보)는 수집하지 않거나 가린다. 본인 개인정보(학번, 이름, 휴대폰, IP)가 나오는 표도 버린다. 사용자가 조교인 강좌에서도 채점자 권한으로만 보이는 다른 학생의 제출물, 성적, 명단에는 접근하지 않는다. 강의자료는 로컬에만 두고 재배포하는 기능을 만들지 않는다.
6. **학교가 요청하거나 차단하면 즉시 중단한다.** README에 비공식 고지와 함께 이를 명시한다.
7. **강의자료 본문은 공식 다운로드 경로로만 받는다:** 학교 뷰어가 다운로드를 허용한 파일만, 사용자가 요청할 때 한 건씩 받아 로컬에서 텍스트로 바꿔 제공한다. 다운로드가 꺼진 파일은 뷰어 이미지 OCR이나 역분석으로 우회하지 않는다. 일괄 다운로드와 VOD는 다루지 않는다. (`docs/decisions/0001-lecture-material-content.md`)

## 4. 민감 데이터 취급 (가장 중요)

사이트 조사와 개발 중에는 학번, 이름, 다른 학생 정보, 교수 자료, 세션 쿠키가 담긴 데이터가 생긴다.

| 층 | 위치 | git |
|---|---|---|
| 원본 캡처 (HTML, HAR, 스크린샷, 쿠키, 토큰, 다운로드한 자료) | `.private/` | **절대 커밋 금지** (gitignore) |
| 익명화한 테스트 픽스처 | `tests/fixtures/` | 익명화를 거친 것만 커밋 |
| 분석 결과 (페이지 구조, 엔드포인트 지도, 셀렉터) | `docs/` | 커밋 |

- 원본은 언제나 `.private/` 아래에 저장한다. 저장소의 다른 위치에 두지 않는다.
- 커밋하기 전에 diff에 학번, 실명, `MoodleSession` 쿠키, `wstoken`/`token=` 값, 이메일이 없는지 확인한다. 학번은 형식이 자주 바뀌어 훅이 검사하지 않으므로 직접 확인한다.
- 실제 계정 정보, 토큰, 개인 데이터를 커밋 메시지, 이슈, PR 본문, 로그에 쓰지 않는다.
- 실수로 커밋했다면 푸시하지 말고 사용자에게 바로 알린다.

## 5. Git 버전 관리: git flow

혼자 개발하더라도 git flow를 지킨다.

| 브랜치 | 역할 | 출발 → 병합 대상 |
|---|---|---|
| `main` | 릴리스만. 모든 병합 커밋에 `vX.Y.Z` 태그를 붙인다 | — |
| `develop` | 통합 브랜치. 평소 작업의 기준 | `main`에서 생성 |
| `feature/<이름>` | 기능, 문서, 조사 기록 | `develop` → `develop` |
| `release/<x.y.z>` | 버전 올리기, CHANGELOG, 마지막 수정 | `develop` → `main` + `develop` |
| `hotfix/<x.y.z>` | 배포 버전의 긴급 수정 (예: 사이버캠퍼스 UI 변경으로 파서가 깨졌을 때) | `main` → `main` + `develop` |

- `main`과 `develop`에 직접 커밋하지 않는다. 예외는 저장소의 initial commit뿐이다. `pre-commit` 훅이 이를 강제한다.
- 브랜치 이름은 `feature/<소문자-주제>`, `release/<x.y.z>`, `hotfix/<x.y.z>` 형식만 쓴다. 훅이 다른 이름을 막는다.
- 문서와 조사 작업도 feature 브랜치에서 한다. 이름은 `feature/docs-<주제>`, `feature/research-<주제>` 형식이다.
- 병합은 GitHub PR의 병합 커밋(Create a merge commit)으로만 한다. squash와 rebase merge는 저장소 설정에서 막아 두었다.
- 버전은 SemVer를 따른다. 1.0.0 전까지는 `0.y.z`를 쓴다.

### 병합은 PR로만

`main`과 `develop`은 GitHub 보호 브랜치다(PR 필수, 승인 수 0). 저장소 관리자(사용자 본인)만 급할 때 직접 푸시할 수 있도록 관리자 예외를 열어 두었다. **에이전트는 이 예외를 쓰지 않는다.** 사용자의 계정 권한으로 실행되더라도 `main`/`develop`에 직접 푸시하지 말고 항상 PR로 병합한다.

- **feature → develop**
  ```sh
  git push -u origin feature/<주제>
  gh pr create --base develop --fill
  gh pr merge --merge          # 사용자가 병합을 요청했을 때만
  git switch develop && git pull --ff-only
  ```
- **release:** `develop`에서 `release/x.y.z`를 만들고 버전과 CHANGELOG를 고친다. `main`으로 PR을 열어 병합한 뒤, `main`의 병합 커밋에 `vX.Y.Z` 태그를 붙여 푸시한다. 이어서 `release/x.y.z` → `develop` PR로 변경을 되돌려 넣는다.
- **hotfix:** `main`에서 `hotfix/x.y.z`를 만든다. `main`으로 PR을 병합하고 태그를 붙인 뒤, `hotfix/x.y.z` → `develop` PR을 연다.
- 병합된 feature 브랜치는 사용자가 요청하면 로컬과 원격에서 지운다.
- 커밋, 푸시, 병합, 브랜치 삭제는 사용자가 요청했을 때만 한다.

### 커밋 메시지

[Conventional Commits](https://www.conventionalcommits.org/) 형식을 쓴다. 타입은 영어로, 설명은 한국어로 써도 된다.

```
<type>(<scope>): <설명>

<본문: 무엇을 왜 바꿨는지>
```

- 타입: `feat`, `fix`, `docs`, `refactor`, `test`, `chore`, `build`, `ci`
- 예: `docs(research): 시장·약관 사전 조사 추가`, `feat(board): ubboard 공지 목록 조회`

## 6. 문서 구조

```
docs/
  research/     # 날짜를 붙인 조사 기록 (YYYY-MM-DD-<주제>.md). 작성 후 수정하지 않는다
  decisions/    # ADR (NNNN-<제목>.md). 조사에서 나온 결정만 짧게. 계속 유지한다
  reviews/      # 날짜를 붙인 독립 리뷰 기록 (YYYY-MM-DD-<주제>.md). 작성 후 수정하지 않는다
  architecture.md  # 현재 설계. 계속 갱신한다
```

- 리뷰 문서도 그 시점의 스냅샷이다. 지적 사항의 처리 결과는 해당 PR과 CHANGELOG에 남긴다.
- 조사 문서는 그 시점의 스냅샷이다. 사실이 바뀌면 기존 문서를 고치지 않고 새 날짜의 문서를 추가한다.
- 설계 결정이 바뀌면 기존 ADR의 상태를 `Superseded`로 바꾸고 새 ADR을 쓴다.
- 문서는 한국어로 쓴다. 코드, 식별자, 커밋 타입은 영어를 쓴다.

## 7. 작업을 이어받을 때

1. 이 파일, `docs/decisions/`, 가장 최근의 `docs/research/` 문서 순서로 읽는다.
2. `git status`와 `git branch -a`로 진행 중인 feature 브랜치가 있는지 확인한다. 이어서 할 작업이면 그 브랜치로 옮기고, 새 작업이면 §0 체크리스트를 따른다.
3. 실제 사이트에 접근하는 작업은 사용자 본인 계정과 세션으로만 한다. 가짜 계정을 만들거나, 인증을 우회하거나, 다른 사람의 계정을 쓰는 시도는 하지 않는다.
4. 결정이 필요한 일은 추측하지 말고 사용자에게 묻는다. 특히 공개 범위, 학교 문의, 설계 원칙 변경이 그렇다.

## 8. 개발 환경

스택은 `docs/decisions/0002-python-stack.md`를 본다. Python 3.11 이상, 의존성 관리는 uv, MCP는 **MCP Python SDK v2(`MCPServer`)**를 쓴다.

```sh
uv sync                      # 의존성 설치 (.venv)
uv run pytest                # 테스트
uv run ruff check            # 린트 (uv run ruff format으로 포맷)
uv run pyright               # 타입 검사
uv run gachon-mcp            # stdio MCP 서버 실행 (login, logout, status, cache clear 하위 명령)
```

CI(`.github/workflows/ci.yml`)는 `ruff check`, `ruff format --check`, `pyright`, `pytest`를 모두 통과해야 한다.

### 코드 규칙

- **사이트 요청은 `src/gachon_mcp/http.py`의 `CyberCampusClient`(iCal은 `fetch_ical`)로만 한다.** httpx를 직접 쓰지 않는다. 이 모듈이 GET 전용(예외: 뷰어 상태 조회 전용 메서드 `ubfile_download_allowed` 한 건, ADR 0003), 호스트·포트 검사, 경로 허용 목록(+차단 목록), 리다이렉트, 응답 크기·전체 시간 상한, 속도 제한, 세션 만료 감지를 맡는다. 새 도구가 다른 경로를 요청하면 `http.py`의 `_ALLOWED_PATHS`에 추가해야 한다(계약 파일이므로 먼저 묻는다). 임의 URL·본문으로 POST하는 메서드는 만들지 않는다.
- **도구는 `tools/<m>.py`의 `register()` 안에서만 등록하고 `gachon_tool` 데코레이터를 쓴다.** `server.py`는 고치지 않는다. `@mcp.tool()`이 바깥, `@gachon_tool`이 안쪽이다.
  ```python
  from mcp.server.mcpserver import MCPServer

  from gachon_mcp.tools._common import client, gachon_tool


  def register(mcp: MCPServer) -> None:
      @mcp.tool()
      @gachon_tool
      async def list_courses() -> list[Course]:
          """수강 중인 강좌 목록."""
          async with client() as c:
              html = await c.get_html("/local/ubion/user/")
          return parse_my_courses(html)
  ```
- 도구의 반환 모델(pydantic)은 모듈 최상위에 정의한다. `register()` 안에 두면 `from __future__ import annotations` 때문에 SDK가 반환 타입을 찾지 못한다.
- MCP SDK는 `ToolError` 메시지 앞에 `Error executing tool <이름>: `을 붙인다. 테스트에서 오류 문장은 `==`가 아니라 `endswith`나 `in`으로 비교한다.
- 사용자에게 보일 오류는 `errors.py`의 `GachonError` 하위 클래스로 낸다. `gachon_tool`이 `user_message`를 MCP 오류로 바꾸고, 반환값은 `privacy.scrub_obj`를 거친다.
- **파서는 HTML 문자열을 받는 순수 함수로 짜고 셀렉터는 `parsers/`에만 둔다.** 공용 도우미는 `parsers/_base.py`에 있다. selectolax는 `selectolax.lexbor`만 쓴다(`selectolax.parser`는 1.0에서 import 오류).
- 다른 학생 정보, 본인 학번·이름·휴대폰·IP가 나오는 표는 파서 단계에서 버린다(§3-5).
- 픽스처는 익명화된 것만 `tests/fixtures/`에 커밋한다. 테스트에서 `load_fixture("<경로>")` fixture로 읽는다. 원본은 `.private/`에 둔다(§4).
- 테스트의 네트워크는 모두 respx로 모킹한다. 키체인은 conftest의 메모리 backend가 자동으로 대신한다. 가짜 쿠키·토큰 값도 pre-commit 훅 패턴(16자 이상 영숫자 쿠키, 32자 hex 토큰, 학교 이메일)에 걸리지 않게 짓는다.
- **워커는 실사이트(cyber.gachon.ac.kr)에 접속하지 않는다.** 실사이트 확인은 사용자 본인 세션으로 오케스트레이터가 따로 한다.
- **계약 파일은 오케스트레이터 승인 없이 바꾸지 않는다:** `pyproject.toml`(`uv.lock` 포함), `src/gachon_mcp/http.py`, `server.py`, `tools/_common.py`, `parsers/_base.py`, `config.py`, `errors.py`. 바꿔야 하면 먼저 묻는다.
