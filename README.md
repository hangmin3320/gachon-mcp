# gachon-mcp

가천대학교 사이버캠퍼스(https://cyber.gachon.ac.kr)를 LLM이 읽을 수 있게 해 주는 **비공식** 로컬 MCP 서버입니다. 읽기 전용입니다.

> [!IMPORTANT]
> **이 프로젝트는 가천대학교가 만들거나 승인한 도구가 아닙니다.** 학생 개인이 만든 비공식 도구이며, 학교·(주)유비온과 관계가 없습니다.
> 학교가 중단을 요청하거나 접근을 막으면 바로 개발과 배포를 멈춥니다([학교 요청 시 중단](#학교-요청-시-중단)).

Claude, Codex 같은 MCP 클라이언트에 연결하면 "이번 주 마감 뭐 있어?", "새 공지 요약해줘"처럼 물어볼 수 있습니다. 공지, 주차별 수업자료(텍스트 공지 포함), 과제·퀴즈 마감, 출석·성적을 사이버캠퍼스에 직접 들어가지 않고 조회합니다.

## 목차

- [할 수 있는 것](#할-수-있는-것)
- [원칙](#원칙)
- [데이터 흐름](#데이터-흐름)
- [요구사항](#요구사항)
- [설치와 연결](#설치와-연결)
- [처음 쓰기](#처음-쓰기)
- [CLI](#cli)
- [문제 해결](#문제-해결)
- [학교 요청 시 중단](#학교-요청-시-중단)
- [개발](#개발)

## 할 수 있는 것

도구는 15개입니다. 모두 읽기 전용입니다.

| 도구 | 하는 일 | 예시 질문 |
|---|---|---|
| `server_info` | 서버 버전, 읽기 전용 안내, 로그인 세션 저장 여부 | "gachon 서버 버전 알려줘" |
| `login` | 브라우저 창을 열고, 사용자가 직접 통합 로그인(SSO)을 마치면 세션을 키체인에 저장 | "사이버캠퍼스 로그인해줘" |
| `auth_status` | 저장된 세션이 있는지, 지금도 유효한지 확인 (값은 보여 주지 않음) | "로그인 상태 확인해줘" |
| `list_courses` | 수강 중인 강좌 목록(과목명, 학수번호·분반, 학기, 교수, 새 글 여부) | "이번 학기 내 과목 알려줘" |
| `get_course_outline` | 한 강좌의 주차별 구성: 기간, 주차 텍스트 공지, 자료·과제·퀴즈·동영상 | "이 과목 3주차에 뭐 올라왔어?" |
| `list_notices` | 전체 강좌 또는 한 강좌의 공지 목록(제목·본문 검색 가능) | "새 공지 있어?", "시험 관련 공지 찾아줘" |
| `get_notice` | 공지 한 건의 본문과 첨부파일 목록(과목공지 게시판 글만) | "그 공지 내용 요약해줘" |
| `list_deadlines` | 앞으로 N일(기본 14, 최대 60) 안에 마감되는 과제·퀴즈·동영상·일정 | "이번 주 마감 뭐 있어?" |
| `list_todo` | 마감 예정 중 아직 내지 않은 과제(가까운 순으로 최대 20개 확인) | "안 낸 과제 있어?" |
| `get_assignment` | 과제 하나의 설명, 제출·채점 여부(제출 파일은 개수와 형식만), 남은 기한, 성적·피드백 | "이 과제 제출 요건 알려줘" |
| `list_quizzes` | 한 강좌의 퀴즈 목록과 종료 일시, 성적 | "이 과목 퀴즈 언제 닫혀?" |
| `get_material_text` | 강의자료 한 건을 학교가 허용한 다운로드 경로로 받아 텍스트로 변환(PDF, PPTX, DOCX, TXT, MD) | "1주차 강의자료 요약해줘" |
| `list_folder` | 폴더 활동 안의 파일 목록 | "이 폴더에 어떤 자료가 있어?" |
| `get_progress` | 주차별 동영상(VOD) 출석 인정 현황(출석·지각·결석) | "출석 인정 시간 다 채웠어?" |
| `get_grades` | 한 강좌의 본인 성적 항목과 피드백 | "이 과목 성적 나왔어?" |

과목명이나 번호를 몰라도 됩니다. LLM이 `list_courses`로 강좌를 찾은 뒤 다른 도구를 이어서 부릅니다.

## 원칙

- **로컬 실행:** 사용자 PC에서 stdio로만 실행됩니다. 인증정보를 맡아 대신 접속하는 원격 서버는 없습니다.
- **읽기 전용:** 과제 제출, 글쓰기, 출석이나 동영상 시청 기록 조작 같은 쓰기 동작은 구현하지 않습니다. 사이버캠퍼스에는 도구가 쓰는 경로(허용 목록)로만 GET 요청을 보냅니다. 예외는 하나뿐입니다. 강의자료를 받기 전에 학교 뷰어가 쓰는 것과 같은 상태 조회 요청(POST) 한 건으로 다운로드 허용 여부를 확인합니다([ADR 0003](docs/decisions/0003-viewer-state-post.md)).
- **공지를 열면** 사이버캠퍼스의 읽음 표시와 조회수가 바뀔 수 있습니다.
- **비밀번호를 받지 않음:** 사용자가 브라우저에서 학교 통합 로그인(SSO)을 직접 합니다. 이 도구는 아이디와 비밀번호를 보지 않습니다.
- **서버 부하 최소화:** 요청은 한 번에 하나씩, 요청 사이 최소 1초 간격(`GACHON_MCP_MIN_INTERVAL`로 조정할 수 있고, 최소 0.5초)을 둡니다. 백그라운드 폴링은 하지 않습니다.
- **다른 학생 정보 미수집:** 작성자 외의 참여자 목록, 다른 학생의 제출물·성적·명단은 읽지 않습니다. 질의응답·일반 게시판 글은 다른 학생의 글이라 열지 않습니다. 본인 학번·이름·연락처·IP가 나오는 표도 버립니다. 조교로 들어간 강좌에서도 마찬가지입니다.
- **출력 안전망:** 도구 출력에서 휴대폰 번호, IP, 이메일, 학번으로 보이는 숫자(19·20으로 시작하는 8~10자리, 날짜·URL 속 숫자 제외)를 가립니다. 교수 이메일도 함께 가려집니다. 학번 마스킹은 환경변수 `GACHON_MCP_KEEP_IDS=1`로 끌 수 있습니다. 본인 이름은 가리지 않습니다.
- **강의자료는 허용된 것만:** 학교 뷰어가 다운로드를 허용한 파일만, 요청할 때 한 건씩 받습니다. 다운로드가 꺼진 자료는 우회하지 않습니다. 일괄 다운로드와 동영상(VOD) 다운로드는 하지 않습니다.

## 데이터 흐름

어떤 데이터가 어디로 가는지 정직하게 적습니다. 쓰기 전에 꼭 읽어 주세요.

| 데이터 | 저장·전달 위치 |
|---|---|
| 로그인 세션 쿠키, 일정(iCal) 내보내기 URL | **OS 키체인**에만 저장합니다(macOS 키체인, Windows 자격 증명 관리자). 파일이나 로그에 남기지 않습니다. |
| 강의자료에서 추출한 텍스트 | 이 PC의 사용자 캐시 폴더에만 **최대 7일** 동안 둡니다(원본 파일은 저장하지 않습니다). 만료된 항목은 하루에 한 번 자동으로 지웁니다. `gachon-mcp cache clear`나 `gachon-mcp logout`으로 바로 지울 수 있습니다. |
| **도구 결과(강좌 목록, 공지 본문, 과제 설명, 강의자료 텍스트, 성적 등)** | **사용 중인 LLM 제공자(Anthropic, OpenAI 등)에게 전달됩니다.** MCP 클라이언트가 도구 결과를 모델에 보내기 때문입니다. 제공자가 이 데이터를 어떻게 보관·이용하는지는 각 제공자의 정책을 따릅니다. |

이 서버 자체는 학교 사이트(`cyber.gachon.ac.kr`, 로그인 때 `sso.gachon.ac.kr`) 외의 다른 곳으로 데이터를 보내지 않습니다(설치할 때 `uvx`가 GitHub·PyPI에서 패키지를 받는 것은 별개입니다). 하지만 LLM에 넘어간 내용은 이 서버가 통제할 수 없습니다. 민감한 자료라면 묻기 전에 한 번 더 생각해 주세요.

**사용자의 책임**

- 조회한 공지, 강의자료, 성적은 본인의 학습 목적으로만 사적으로 이용하세요.
- 강의자료와 공지를 다른 사람에게 재배포하거나 공개된 곳에 올리지 마세요. 강의자료의 저작권은 교수자와 학교에 있습니다.
- 학교 학칙과 사이버캠퍼스 이용 안내를 따르는 것은 사용자 본인의 책임입니다.
- 다른 학생의 **이름**은 구조 없이 가릴 수 없습니다. 공지나 자료 본문에 다른 학생 이름이 있으면 그대로 전달될 수 있으니, 출력을 다른 곳에 옮길 때 주의하세요.
- iCal 내보내기 URL이 유출됐다고 생각되면 학교 계정 비밀번호를 바꾸세요. `logout`은 이 PC의 키체인만 지웁니다.

## 요구사항

- **운영체제:** macOS 또는 Windows. Linux는 아직 검증하지 않았습니다(키체인 backend가 필요합니다).
- **[uv](https://docs.astral.sh/uv/getting-started/installation/)**: Python과 의존성을 알아서 설치합니다. Python을 따로 깔 필요는 없습니다(3.11 이상이 필요하며 uv가 받아 옵니다).
- **Chrome 또는 Edge:** 로그인 창을 띄울 때 씁니다. 둘 다 없으면 Playwright의 Chromium을 한 번 설치합니다.
  ```sh
  uvx --from git+https://github.com/hangmin3320/gachon-mcp playwright install chromium
  ```
  gachon-mcp 안의 Playwright 버전과 맞는 Chromium을 받습니다. 그냥 `uvx playwright install chromium`도 대개 동작하지만 버전이 어긋날 수 있습니다.

## 설치와 연결

> [!NOTE]
> 저장소가 아직 **private**입니다. 지금은 `hangmin3320/gachon-mcp` 저장소에 접근 권한이 있는 GitHub 계정으로 git 인증이 되어 있어야 설치됩니다(예: `gh auth login`을 마친 상태).
> 공개 후에는 PyPI에 올려 `uvx gachon-mcp`로 설치할 수 있게 할 **예정**입니다.

모든 클라이언트에서 실행하는 명령은 같습니다.

```sh
uvx --from git+https://github.com/hangmin3320/gachon-mcp gachon-mcp
```

런타임 의존성에는 메이저 버전 상한을 두었습니다. 설치 버전을 고정하려면 `uvx --from git+https://github.com/hangmin3320/gachon-mcp@<태그> gachon-mcp`처럼 릴리스 태그를 지정하세요.

`uvx`가 처음 실행될 때 의존성을 받느라 수십 초 걸릴 수 있습니다. 미리 한 번 받아 두면 클라이언트가 시간 초과로 서버를 놓치지 않습니다.

```sh
uvx --from git+https://github.com/hangmin3320/gachon-mcp gachon-mcp --help
```

### Claude Code

```sh
claude mcp add gachon -- uvx --from git+https://github.com/hangmin3320/gachon-mcp gachon-mcp
```

- `--` 뒤는 서버 실행 명령으로 그대로 전달됩니다.
- 기본 범위는 `local`(지금 프로젝트에서 나만)입니다. 모든 프로젝트에서 쓰려면 `--scope user`를 붙입니다(`claude mcp add --scope user gachon -- …`).
- `claude mcp list`로 연결을 확인합니다.

공식 문서: [Connect Claude Code to tools via MCP](https://code.claude.com/docs/en/mcp)

### Claude Desktop

Claude Desktop 메뉴에서 **Settings… → Developer → Edit Config**를 누르면 설정 파일이 열립니다(없으면 새로 만듭니다).

| OS | 설정 파일 위치 |
|---|---|
| macOS | `~/Library/Application Support/Claude/claude_desktop_config.json` |
| Windows | `%APPDATA%\Claude\claude_desktop_config.json` |

```json
{
  "mcpServers": {
    "gachon": {
      "command": "uvx",
      "args": [
        "--from",
        "git+https://github.com/hangmin3320/gachon-mcp",
        "gachon-mcp"
      ]
    }
  }
}
```

이미 다른 서버가 있으면 `mcpServers` 안에 `"gachon": {…}`만 추가합니다. 저장한 뒤 **Claude Desktop을 완전히 종료하고 다시 실행**해야 적용됩니다.

- `uvx`를 찾지 못한다는 오류가 나면 `command`에 절대 경로를 씁니다. 경로는 터미널에서 `which uvx`(macOS) 또는 `where uvx`(Windows)로 확인합니다.
- 로그: macOS `~/Library/Logs/Claude/mcp*.log`, Windows `%APPDATA%\Claude\logs`

공식 문서: [Connect to local MCP servers](https://modelcontextprotocol.io/docs/develop/connect-local-servers)

### Codex

`~/.codex/config.toml`에 추가합니다.

```toml
[mcp_servers.gachon]
command = "uvx"
args = ["--from", "git+https://github.com/hangmin3320/gachon-mcp", "gachon-mcp"]
startup_timeout_sec = 60
tool_timeout_sec = 330
```

- `startup_timeout_sec`(기본 10초): `uvx`가 처음 의존성을 받는 시간을 고려해 늘렸습니다.
- `tool_timeout_sec`(기본 60초): `login` 도구는 사용자가 브라우저에서 로그인을 마칠 때까지 최대 5분 기다리므로 늘렸습니다. 늘리지 않으려면 로그인만 터미널에서 하세요([처음 쓰기](#처음-쓰기)).
- CLI로 추가할 수도 있습니다: `codex mcp add gachon -- uvx --from git+https://github.com/hangmin3320/gachon-mcp gachon-mcp` (이 경우 위 시간 설정은 `config.toml`에서 따로 넣습니다).

공식 문서: [Codex – Model Context Protocol](https://developers.openai.com/codex/mcp)
(이 설정은 문서 요약을 바탕으로 적었습니다. 키 이름과 기본값은 문서에서 한 번 더 확인해 주세요. **확인 필요**)

### 그 밖의 클라이언트

stdio MCP 서버를 지원하는 클라이언트라면 아래 명령을 등록하면 됩니다. 환경 변수나 인자는 필요 없습니다.

```
command: uvx
args:    --from git+https://github.com/hangmin3320/gachon-mcp gachon-mcp
```

## 처음 쓰기

1. 클라이언트에서 **"사이버캠퍼스 로그인해줘"**라고 말합니다. `login` 도구가 PC에 브라우저 창을 엽니다.
2. 열린 창에서 평소처럼 학교 통합 로그인을 **직접** 합니다. 5분 안에 마치면 세션이 키체인에 저장됩니다.
3. 이제 "내 과목 알려줘", "이번 주 마감 뭐 있어?"처럼 물어보면 됩니다.

클라이언트에서 로그인이 잘 안 되면 터미널에서 직접 로그인해도 됩니다. 저장되는 키체인은 같습니다.

```sh
uvx --from git+https://github.com/hangmin3320/gachon-mcp gachon-mcp login
```

세션이 만료되면 도구가 "로그인 세션이 만료되었습니다" 오류를 냅니다. 같은 방법으로 다시 로그인하세요.

## CLI

```
gachon-mcp [serve]      stdio MCP 서버 실행 (명령을 생략하면 serve)
gachon-mcp login        브라우저에서 직접 로그인하고 세션을 키체인에 저장
gachon-mcp logout       키체인에서 세션과 iCal URL 삭제, 강의자료 캐시 삭제
gachon-mcp status       세션과 iCal URL 저장 여부 표시 (값은 출력하지 않음)
gachon-mcp cache clear  강의자료 로컬 캐시 삭제
```

`uvx`로 쓸 때는 앞에 `uvx --from git+https://github.com/hangmin3320/gachon-mcp`를 붙입니다.

## 문제 해결

**"로그인이 필요합니다" / "로그인 세션이 만료되었습니다"**
사이버캠퍼스 세션은 일정 시간이 지나면 끝납니다. "로그인해줘"라고 하거나 터미널에서 `gachon-mcp login`을 실행하세요. `gachon-mcp status`로 세션이 저장돼 있는지 볼 수 있습니다.

**로그인 브라우저가 열리지 않음**
Chrome → Edge → Playwright Chromium 순서로 찾습니다. 셋 다 없으면 `uvx --from git+https://github.com/hangmin3320/gachon-mcp playwright install chromium`을 실행하세요. 오류 메시지가 안내하는 `uv run playwright …`는 저장소를 받아 개발할 때의 명령입니다. 클라이언트에서 도구가 시간 초과로 끊기면(특히 Codex 기본 60초) 터미널에서 `gachon-mcp login`으로 로그인하세요.

**"다운로드가 허용되지 않았습니다" (`allowed=false`)**
교수자가 학교 뷰어에서 다운로드를 꺼 둔 자료입니다. 이 도구는 이런 자료를 우회해서 읽지 않습니다(화면 캡처 OCR 등도 하지 않습니다). 사이버캠퍼스에서 직접 보세요. HWP, 이미지, zip처럼 텍스트로 바꾸지 못하는 형식은 `supported=false`로 나옵니다.

**조교로 들어간 강좌에서 일부 도구가 거절함**
조교·교수 권한 강좌에서는 진도·성적 화면이 수강생 전체 정보를 보여 줍니다. 다른 학생의 정보를 읽지 않는다는 원칙 때문에 `get_progress`와 `get_grades`는 이런 화면을 읽지 않고 "다른 학생의 정보가 함께 보이는 화면(조교·교수 권한)이라 읽지 않습니다" 오류를 냅니다. 조교로 들어간 강좌의 진도·성적은 지원하지 않습니다. `get_assignment`는 학생 상태 대신 대상자 수·제출 수·채점 필요 수 같은 요약만 돌려줍니다.

**"페이지 구조가 예상과 다릅니다"**
사이버캠퍼스 화면이 바뀌었을 수 있습니다. 개인정보를 빼고 어떤 도구에서 났는지 이슈로 알려 주세요.

## 학교 요청 시 중단

학교(원격교육운영지원센터, 교수학습개발센터 등)나 사이버캠퍼스 운영사가 중단을 요청하거나 이 도구의 접근을 차단하면, 즉시 개발과 배포를 멈추고 저장소를 비공개로 돌리거나 보관(archive)합니다.

## 문의

버그와 제안은 GitHub 이슈로 남겨 주세요. 이슈에 학번, 이름, 쿠키, 토큰, 강의자료 내용 같은 개인정보를 붙이지 마세요.

## 라이선스

MIT

## 개발

기여 규칙(git flow, 민감 데이터 취급, 코드 규칙)은 [AGENTS.md](AGENTS.md)에 있습니다. 설계 결정은 [`docs/decisions/`](docs/decisions/)를 보세요.

```sh
bash scripts/setup.sh   # git 훅 활성화
uv sync                 # 의존성 설치
uv run pytest           # 테스트
uv run ruff check       # 린트
uv run pyright          # 타입 검사
uv run gachon-mcp       # 로컬에서 서버 실행
```

테스트는 익명화한 픽스처와 모킹만 쓰며 실제 사이버캠퍼스에 접속하지 않습니다.
