# 보안·개인정보 독립 리뷰 (2026-12-22)

- 대상: `develop` 기준 `f646d1d`(PR #21 병합 시점)
- 범위: `src/gachon_mcp/` 전체, `tests/`, `tests/fixtures/`, `pyproject.toml`, `uv.lock`
- 방법: 코드를 직접 읽고, 정책 함수를 로컬에서 실행해 확인했다. 실사이트에는 접속하지 않았다.
- 리뷰어는 구현에 참여하지 않았다. 구현 워커의 설명은 믿지 않고 코드로 확인했다.
- `feature/privacy-own-name`은 리뷰 시점에 `develop`과 같은 커밋이라 코드가 없었다. 그래서 브리프에 적힌 **설계**를 리뷰했다(M6).

## 요약

High는 없다. 지금 있는 도구는 모두 고정 경로와 정수 인자로만 요청하고, 사용자가 URL을 넘기는 유일한 입력(`get_material_text(url=)`)도 정규식으로 좁혀 두었다. 그래서 차단 목록(blocklist)의 빈틈은 대부분 서버 리다이렉트나 앞으로 추가할 코드로만 닿는다. 심각도는 "실제로 도구에서 닿는가"를 기준으로 매겼다.

| 심각도 | 항목 | 파일:줄 | 권고 |
|---|---|---|---|
| Medium | M1. 다운로드가 꺼진 자료인지 확인하지 않고 `download.php`를 바로 호출한다(ADR 0001 결정 1·2) | `tools/materials.py:158-164`, `materials/fetch.py:52-61` | 뷰어 페이지에 다운로드 URL이 있는지 먼저 보고, 없으면 `allowed=False` |
| Medium | M2. 차단 목록에 빠진 경로가 많다(다른 학생 로그·진도·퀴즈 보고서, 성적 내보내기, 제출물 보기 action) | `http.py:44-59`, `http.py:75-91` | 차단 목록을 도구가 실제로 쓰는 경로의 허용 목록(allowlist)으로 바꾼다 |
| Medium | M3. `get_notice`가 질의응답 게시판도 열 수 있어 다른 학생의 이름·본문이 나간다 | `tools/notices.py:67-76`, `parsers/notices.py:293` | 공지 게시판으로 제한하거나, 작성자가 교수자가 아니면 작성자를 가린다 |
| Medium | M4. 본인 제출 파일명(흔히 `학번_이름_…`)이 `get_assignment.files`로 그대로 나간다 | `parsers/deadlines.py:463-482` | 파일명 대신 개수와 확장자만 주거나, 학번·이름을 가린다 |
| Medium | M5. 공지 본문, 자료 본문, 주차 텍스트 공지 속 다른 학생의 학번·이름(점수 공지, 조 편성표 등)을 걸러 내는 장치가 없다 | `privacy.py:14-22` | 학번형 숫자를 마스킹하는 안전망을 추가한다(옵트아웃 가능) |
| Medium | M6. 본인 이름 가리기 설계(`feature/privacy-own-name`)에 빈틈이 있다 | (설계) `privacy.py`, `auth/store.py:34-38` | 아래 체크리스트를 구현과 테스트에 반영한다 |
| Low | L1. PATH_INFO(`/user/index.php/x`)로 차단 목록을 비켜 갈 수 있다(리다이렉트로만 닿는다) | `http.py:65-91` | M2의 허용 목록으로 함께 해결. 당장은 `.php/` 뒤를 잘라 비교 |
| Low | L2. pluginfile 허용 정규식은 처음 URL에만 걸리고, 리다이렉트 대상에는 차단 목록만 걸린다 | `materials/fetch.py:64-66`, `http.py:319-323` | `get_download`에 리다이렉트 대상 검사 콜백을 넘긴다 |
| Low | L3. `get_html`·`fetch_ical`에는 응답 크기 상한이 없고, timeout은 전체가 아니라 단계별이다 | `http.py:339-348`, `http.py:413-421` | HTML도 스트리밍으로 받아 상한(예: 5MB)을 둔다 |
| Low | L4. 캐시 TTL은 같은 키를 다시 읽을 때만 적용된다. 원본 `.bin`은 쓰이지 않는데 남는다. `logout`이 캐시를 지우지 않는다 | `materials/cache.py:63-81`, `cli.py:28-33` | 접근할 때마다 만료 파일을 청소하고, `.bin`은 저장하지 않는다 |
| Low | L5. 호스트만 비교하고 포트는 비교하지 않는다(`:8443`에도 쿠키를 보낸다) | `http.py:292-296`, `materials/fetch.py:36` | `parts.port`가 `None`이거나 443인지도 확인한다 |
| Low | L6. `scrub`이 `010.1234.5678`, `+82 10-…`, IPv6, 이메일을 놓친다 | `privacy.py:14-22` | 정규식을 넓힌다 |
| Low | L7. 게시판 첨부 DOCX/PPTX의 압축 폭탄으로 메모리를 소진시킬 수 있다 | `materials/extract.py:143-176` | 압축 해제 총량을 검사한 뒤 파싱한다 |
| Low | L8. 의존성이 하한만 있어 `uvx`·`pip` 설치는 `uv.lock`을 따르지 않는다 | `pyproject.toml` `[project].dependencies` | README에 고정 설치 방법을 적고, 주요 의존성에 상한을 둔다 |
| Info | I1~I7 (아래 본문) | — | — |

## 1. 쓰기 요청과 정책 우회

### 확인함
- **GET만 보낸다.** `CyberCampusClient`가 요청을 만드는 곳은 `http.py:303`의 `build_request("GET", url)` 한 곳뿐이다. `fetch_ical`은 `client.get`만 쓴다(`http.py:414`). 다른 모듈은 httpx를 직접 쓰지 않는다(`materials/cache.py`가 `httpx.URL`을 URL 정규화에만 쓴다). Playwright 로그인은 사용자가 직접 조작하는 브라우저이고, 코드가 폼에 값을 넣지 않는다(`auth/browser_login.py`).
- **호스트 검사.** 처음 요청과 모든 리다이렉트 대상에 스킴과 호스트를 확인한다(`http.py:289`, `http.py:322`). `//evil.example/x`, `https://evil@cyber…` 같은 입력은 `hostname` 비교에서 걸리거나 무해하다.
- **리다이렉트.** 직접 따라가고, 최대 5회이며, 로그인 경로로 가면 세션 만료로 처리한다(`http.py:301-324`).
- **`..`·인코딩 한 번.** `unquote` 다음 `normpath`를 하므로 `/a/../user/index.php`, `/user/%69ndex.php`, `/user//index.php`는 막힌다.
- **같은 키 반복.** `action=view&action=grading`은 `parse_qs`가 둘 다 모으므로 막힌다. 대소문자(`GRADING`)도 막힌다.

### M2. 차단 목록에 빠진 경로 (Medium)

`check_path_allowed`(`http.py:75-91`)는 차단 목록 방식이다. 로컬에서 실행해 보니 아래 경로는 모두 **허용**됐다.

```
/report/log/user.php?id=1&course=2                 # 사용자 활동 로그
/report/outline/user.php?id=1&course=2&mode=complete
/report/participation/index.php?id=2               # 참여자별 참여 보고서
/mod/quiz/report.php?id=1&mode=overview            # 퀴즈 응시자 전체 보고서
/grade/export/xls/index.php?id=2                   # 성적 내보내기(채점자)
/grade/report/user/index.php?id=2&userid=0         # 채점자의 '모든 사용자' 성적
/report/ubcompletion/progress.php?id=2&userid=99   # 다른 사용자 진도
/mod/assign/view.php?id=1&action=viewpluginassignsubmission&sid=5&plugin=file
/mod/assign/view.php?id=1&action=downloadselected
```

조교 권한 강좌에서는 이 경로들이 다른 학생의 정보를 보여 준다. 지금은 도구가 이 URL을 만들지 않으므로 서버 리다이렉트나 앞으로 추가할 도구로만 닿는다. 하지만 차단 목록은 "새 도구가 실수해도 막아 주는 안전망"으로 설명돼 있는데, 빈 곳이 이렇게 많으면 그 역할을 하지 못한다.

**재현**

```python
import pytest
from gachon_mcp.errors import BlockedPathError
from gachon_mcp.http import check_path_allowed

B = "https://cyber.gachon.ac.kr"

@pytest.mark.parametrize("path", [
    "/report/log/user.php?id=1&course=2",
    "/mod/quiz/report.php?id=1&mode=overview",
    "/grade/export/xls/index.php?id=2",
    "/mod/assign/view.php?id=1&action=viewpluginassignsubmission&sid=5",
    "/user/index.php/x?id=1",   # L1
])
def test_should_block(path):
    with pytest.raises(BlockedPathError):   # 지금은 실패한다
        check_path_allowed(B + path)
```

**수정안: 허용 목록으로 바꾼다.** 도구가 쓰는 경로는 12개 정도다. 리다이렉트로 도착하는 경로(`user_progress_a.php`)도 넣는다. 쿼리의 사용자 지정 키(`userid`, `user`, `sid`)는 일괄 거부한다.

```diff
--- a/src/gachon_mcp/http.py
+++ b/src/gachon_mcp/http.py
@@
-_BLOCKED_ACTIONS = frozenset({"grading", "downloadall", "grader"})
+# 도구가 실제로 요청하거나 서버가 리다이렉트로 보내는 경로만 허용한다.
+_ALLOWED_PATHS = frozenset({
+    "/", "/course/view.php", "/calendar/view.php", "/calendar/export_execute.php",
+    "/mod/ubboard/my.php", "/mod/ubboard/article.php",
+    "/mod/assign/view.php", "/mod/quiz/index.php",
+    "/mod/folder/view.php", "/mod/ubfile/view.php", "/local/ubdoc/download.php",
+    "/report/ubcompletion/progress.php", "/report/ubcompletion/user_progress_a.php",
+    "/grade/report/user/index.php",
+})
+_ALLOWED_PREFIXES = ("/pluginfile.php/",)  # 세부 검사는 materials.fetch
+_ALLOWED_ACTIONS = frozenset({"", "view"})
+_USER_PARAMS = frozenset({"userid", "user", "sid", "rownum"})
@@ def check_path_allowed(url: str) -> None:
-    for blocked in _BLOCKED_PATHS:
-        ...
-    actions = parse_qs(parts.query).get("action", [])
-    if any(a.strip().lower() in _BLOCKED_ACTIONS for a in actions):
-        raise BlockedPathError()
+    if path not in _ALLOWED_PATHS and not path.startswith(_ALLOWED_PREFIXES):
+        raise BlockedPathError()
+    query = parse_qs(parts.query, keep_blank_values=True)
+    if any(a.strip().lower() not in _ALLOWED_ACTIONS for a in query.get("action", [])):
+        raise BlockedPathError()
+    if _USER_PARAMS & {k.lower() for k in query}:
+        raise BlockedPathError()
```

기존 `_BLOCKED_PATHS`는 허용 목록 뒤에 두 번째 방어선으로 남겨도 된다. 허용 목록으로 바꾸면 사이트 구조가 바뀌어 새 리다이렉트 경로가 생길 때 오류가 나지만, 그 오류는 "막혀서 안 열림"이므로 안전한 쪽으로 실패한다. `http.py`는 계약 파일이므로 오케스트레이터가 승인해야 한다.

### L1. PATH_INFO와 기타 변형 (Low)

같은 실행에서 아래 변형도 허용됐다.

| 입력 | 결과 | 실제 위험 |
|---|---|---|
| `/user/index.php/x?id=1`, `/login/logout.php/x` | 허용 | **실제로 위험할 수 있다.** Moodle은 slasharguments 때문에 Apache `AcceptPathInfo`를 켜 두므로 `index.php`가 그대로 실행된다. 리다이렉트로만 닿는다 |
| `/user/index.php/` | 허용 | 위와 같다 |
| `/USER/index.php`, `/ADMIN/` | 허용 | Linux 파일시스템은 대소문자를 구분하므로 404일 가능성이 높다 (Info) |
| `/user/%2569ndex.php` | 허용 | PHP는 한 번만 디코딩하므로 404 (Info) |
| `/user\index.php` | 허용 | 404 (Info) |
| `action=grad-ing`, `action=grading1` | 허용 | `PARAM_ALPHA`는 영문자가 아닌 문자를 지우므로 `grad-ing`은 `grading`이 될 수 있다. `grading1`도 `grading`이 된다. assign의 `action`은 `PARAM_ALPHA`다. 리다이렉트로만 닿는다 (Low) |
| `id=1;action=grading`, `action[]=grading` | 허용 | PHP 기본 구분자는 `&`뿐이고, 배열이면 `optional_param`이 오류를 낸다 (Info) |

**수정안**(M2를 바로 못 할 때): `_normalize_path`에서 `.php/` 뒤를 잘라 비교하고, action 값은 영문자만 남긴 뒤 비교한다.

```diff
 def _normalize_path(path: str) -> str:
     path = unquote(path) or "/"
+    php = path.lower().find(".php/")
+    if php != -1:
+        path = path[: php + 4]          # PATH_INFO 제거
     norm = posixpath.normpath(path)
@@
-    if any(a.strip().lower() in _BLOCKED_ACTIONS for a in actions):
+    if any(re.sub(r"[^a-z]", "", a.lower()) in _BLOCKED_ACTIONS for a in actions):
```

### L5. 포트를 비교하지 않는다 (Low)

`_check_url`(`http.py:292-296`)과 `check_material_url`(`materials/fetch.py:36`)은 `hostname`만 비교한다. 로컬 실행에서 `https://cyber.gachon.ac.kr:8443/pluginfile.php/1/mod_folder/content/0/a.pdf`도 허용됐다. 이 클라이언트는 기본 헤더로 `Cookie`를 보내므로, 그 포트에 세션 쿠키가 간다. 같은 호스트라서 위험은 낮다.

```diff
-        if parts.scheme != self._scheme or (parts.hostname or "").lower() != self._host:
+        if (
+            parts.scheme != self._scheme
+            or (parts.hostname or "").lower() != self._host
+            or parts.port not in (None, 443)
+        ):
```

## 2. 인증정보 취급

### 확인함
- **httpx 로거 고정이 효과가 있다.** 설치된 `httpx`는 진짜 0.29.0이다(`httpx/_client.py:117` `getLogger("httpx")`). mcp가 끌어오는 `httpx2`·`httpcore2`는 이 코드 경로에서 쓰이지 않는다. 루트 로거를 **DEBUG**로 두고 respx로 모킹한 `fetch_ical`과 `get_html`을 실행했는데, 가짜 토큰과 쿠키가 로그에 나오지 않았다.
  ```python
  logging.basicConfig(level=logging.DEBUG, stream=buf)
  await fetch_ical("https://cyber.gachon.ac.kr/calendar/export_execute.php?userid=7&authtoken=FAKE-TOKEN-xyz")
  async with CyberCampusClient("cookie-val-x", min_interval=0) as c:
      await c.get_html("/")
  assert "FAKE-TOKEN" not in buf.getvalue() and "cookie-val-x" not in buf.getvalue()  # 통과
  ```
  respx는 httpcore를 거치지 않으므로 httpcore 로그는 이 실험에서 확인하지 못했다. httpcore 로거도 WARNING으로 고정돼 있다(`http.py:37-38`).
- **예외 메시지.** httpx 예외는 모두 `from None`으로 끊고 고정 문장으로 바꾼다(`http.py:306-309`, `373-374`, `415-418`). `GachonError`의 메시지에는 URL, 쿠키, 토큰이 들어가지 않는다. `list_todo`가 `note`로 내보내는 `user_message`도 고정 문장이다.
- **예상하지 못한 예외.** MCP SDK v2는 `GachonError`가 아닌 예외를 클라이언트에는 `Error executing tool <이름>`으로만 보낸다. 원문은 stderr에 ERROR 로그와 traceback으로 남는다(`mcp/server/mcpserver/server.py:455`). I5 참고.
- **도구 출력.** 픽스처 두 개는 원본에 `sesskey`가 있다(`course/ko_weeks.html`, `deadlines/calendar_upcoming.html`). `parse_course_outline`과 `parse_upcoming` 결과 JSON을 만들어 `sesskey`, `authtoken`, `export_execute`, `userid`, `logout`을 찾았고, 하나도 없었다.
- **캐시 파일 이름.** SHA-256 해시만 쓴다(`materials/cache.py:44-53`).
- **키체인.** 쿠키와 iCal URL은 `keyring`에만 저장한다. `status` 명령과 `auth_status` 도구는 저장 여부만 출력한다(`cli.py:36-44`, `tools/auth.py:19-57`).
- **iCal URL 검증.** 사이버캠퍼스 호스트의 `export_execute.php`이고 `authtoken`이 있을 때만 저장한다(`auth/browser_login.py:85-99`).

### I1. iCal authtoken은 서버에서 만료되지 않는다 (Info)
`gachon-mcp logout`은 로컬 키체인만 지운다. Moodle iCal 토큰은 사용자 비밀번호 해시에서 만들어지므로, 유출되면 비밀번호를 바꿀 때까지 유효하다. README에 "토큰이 유출됐다고 생각되면 비밀번호를 바꾸라"는 문장을 넣기를 권한다.

## 3. 다른 학생 정보

### 확인함
- **채점 화면 차단.** `action=grading`, `downloadall`, `grader`는 막힌다(`http.py:59`). `/grade/report/grader/`, `/user/index.php`, `/user/view.php`, `/message/`도 막힌다.
- **과제 채점자 화면.** `.submissionstatustable`이 없고 `.gradingsummary`가 있으면 `role="grader"`로 판단하고, 요약 수치 세 개와 과제 설명만 담는다(`parsers/deadlines.py:416-425`). `list_todo`는 이 항목을 `skipped_grader`로 세기만 한다(`tools/deadlines.py:188-189`). 피드백에서는 `img.userpicture`나 `/user/` 링크가 있는 값(채점자 이름)을 뺀다(`parsers/deadlines.py:382-385`).
- **진도 보고서.** `table.progressreport`가 있거나 진도 표가 두 개 이상이면 권한 문구로 거부한다(`parsers/progress.py:271-275`). 어떤 표도 찾지 못하면 `ParseError`로 끝나므로, 알 수 없는 형식에서도 데이터를 내보내지 않는다.
- **성적.** `table.user-grade`가 두 개 이상이거나 `select[name=userid]`가 있으면 거부한다(`parsers/progress.py:428-430`).
- **진도 페이지의 개인정보 표와 IP.** `table.user_progress(_table)`만 골라 읽고 `progress_detail`은 읽지 않는다.

### M3. `get_notice`로 질의응답 게시판을 열 수 있다 (Medium)

`get_notice(board_cmid, article_id)`(`tools/notices.py:67-76`)는 어떤 ubboard든 연다. 조사 문서에 따르면 ubboard에는 과목공지와 **질의응답**이 있다(`docs/research/2026-12-14-site-structure.md` 22행, 53행). `get_course_outline`이 질의응답 게시판의 cmid를 `type="ubboard"`로 돌려주므로, LLM이 그 cmid로 `get_notice`를 부를 수 있다. 질의응답 글이면 다음이 그대로 나간다.

- `author`: 다른 학생의 실명. 괄호 속 번호만 지운다(`parsers/notices.py:293`).
- `body`: 질문 본문. 본인 학번이나 연락처를 적는 경우가 흔하다.
- `attachments`: 다른 학생이 올린 파일. `get_material_text(url=…mod_ubboard/attachment…)`로 본문까지 읽을 수 있다(`materials/fetch.py:26-28`).

조교 권한 강좌라면 비밀글까지 보일 수 있다. 파서 주석(`parsers/notices.py:7`)은 "공지 작성자(교수·조교)는 공개 정보"라고 전제하는데, 질의응답 게시판에서는 이 전제가 맞지 않는다.

**재현**(픽스처 없이 파서 동작만 확인)

```python
from gachon_mcp.parsers.notices import parse_notice

QNA = """<div class="ubboard_view"><div class="subject"><h3>질문</h3></div>
<div class="info"><span class="writer"><span class="title">작성자</span> : 학생갑 (0000000000)</span></div>
<div class="content"><div class="text_to_html">제 학번은 2026XXXXXX입니다</div></div></div>"""

n = parse_notice(QNA)
assert n.author == "학생갑"           # 다른 학생 이름이 나간다
assert "2026XXXXXX" in n.body          # 본문 속 학번도 나간다
```

**수정안**(택일)
1. **권장:** `get_notice`가 먼저 `/mod/ubboard/view.php?id={board_cmid}`의 게시판 유형을 확인하거나, `my.php` 목록에 있는 `(board_cmid, article_id)`만 허용한다. `my.php`는 공지만 모은다.
2. 최소한: 작성자가 그 강좌의 교수자(`list_courses`의 `professors`)가 아니면 `author="(학생)"`으로 가리고, 본문에는 M5의 학번 마스킹을 적용한다.
3. `check_material_url`의 `mod_ubboard/attachment`도 같은 기준으로 제한한다.

### I2. 채점자 이름에 링크가 없으면 피드백에 섞인다 (Info)
`_parse_feedback`(`parsers/deadlines.py:382-385`)은 사진이나 `/user/` 링크로 채점자 행을 알아본다. UBION 화면에서 이름이 일반 텍스트로만 나오면 `grade_feedback`에 채점자 이름이 들어간다. 채점자는 교수·조교라 위험은 낮지만, 라벨(`채점자`, `Graded by`)로도 거르기를 권한다.

## 4. 본인 개인정보

### 확인함
- **진도 페이지 맨 위 표(학번, 이름, 휴대폰)와 IP 열은 읽지 않는다.** 출력 단계에서도 휴대폰과 IPv4를 가린다(`privacy.py`).
- `server_info`(`server.py:33-41`)는 `gachon_tool`로 감싸지 않았지만, 개인정보를 돌려주지 않는다.
- 진도·성적 파서는 이름이 있는 `h2` 제목을 읽지 않는다.

### M4. 본인 제출 파일명이 그대로 나간다 (Medium)

`parse_assignment`의 학생 분기는 `.submissionstatustable .lxp-files-list a.text-truncate`의 텍스트를 `files`로 돌려준다(`parsers/deadlines.py:463-482`). 과제 제출 파일명은 대개 `2026XXXXXX_홍길동_과제1.pdf`처럼 학번과 이름을 담는다. 조사 문서도 이 점을 경고한다(§3, 94행). `scrub`은 학번을 보지 않고, 이름 가리기(M6)도 학번은 다루지 않는다.

```python
from gachon_mcp.parsers.deadlines import parse_assignment

HTML = """<div id="region-main"><h2>과제1</h2>
<div class="submissionstatustable"><div class="lxp-files-list">
<a class="text-truncate" href="#">2026XXXXXX_학생갑_과제1.pdf</a></div></div></div>"""

a = parse_assignment(HTML)
assert a.files == ["2026XXXXXX_학생갑_과제1.pdf"]   # 학번과 이름이 그대로 나간다
```

**수정안**: LLM이 알아야 하는 것은 "제출했는지, 몇 개를 어떤 형식으로 냈는지" 정도다.

```diff
-    files: list[str] = []
+    file_count: int = 0
+    file_types: list[str] = []          # ["pdf", "zip"]
```

파일명이 꼭 필요하면 `_mask_student_id()`(M5)와 이름 가리기를 거친 뒤에 내보낸다.

### M5. 다른 학생의 학번·이름이 본문에 섞여 나간다 (Medium)

교수가 올리는 자료와 공지에는 다른 학생의 학번과 이름이 들어 있는 경우가 흔하다. 예를 들면 점수 개별 공지, 조 편성표, 발표 순서, 출석 정정 명단이다. 조사 문서에도 `기말 고사 점수 개별 공지` 과제가 나온다(§3). 이런 내용이 거르지 않은 채 나가는 경로는 다음과 같다.

- `get_notice.body`, `get_notice.attachments[].name`
- `get_material_text.text`. PDF, PPTX 표, DOCX 표를 `" | "`로 이어 붙여 그대로 낸다(`materials/extract.py:133-137`, `171-175`).
- `get_course_outline`의 label `text`와 `description`(2000자에서 자른다)
- `get_assignment.intro`, `intro_files`

`privacy.py` 모듈 설명은 "학번은 형식이 자주 바뀌어 검사하지 않는다"고 한다. 하지만 그 근거는 pre-commit 훅의 오탐 문제다. **출력 안전망**에서는 다소 과하게 가려도 비용이 작다. 가천대 학번은 보통 `20`으로 시작하는 8~10자리 숫자다.

**수정안**(기본 켬, 환경변수로 끌 수 있게)

```diff
+_STUDENT_ID_RE = re.compile(r"(?<![\d\-./:])(?:19|20)\d{6,8}(?![\d\-./:])")
+
 def scrub(text: str) -> str:
     text = _PHONE_RE.sub("[전화번호]", text)
-    return _IPV4_RE.sub("[IP]", text)
+    text = _IPV4_RE.sub("[IP]", text)
+    if os.environ.get("GACHON_MCP_KEEP_IDS") != "1":
+        text = _STUDENT_ID_RE.sub("[학번]", text)
+    return text
```

날짜(`2026-12-22`, `20261222`)와 겹치므로, 구분자가 없는 8자리는 `20YYMMDD`로 해석되면 남기는 예외를 두고 테스트로 고정한다. 다른 학생의 **이름**은 구조 없이 가릴 방법이 없다. README의 "사용자 책임" 문단에 이 한계를 적는다.

### M6. 본인 이름 가리기 설계의 빈틈 (Medium, 설계 리뷰)

브리프에 적힌 설계는 이렇다: 모든 페이지 헤더의 `.user-info-picture h4`에서 이름을 읽고, `scrub_obj`가 그 이름을 `(본인)`으로 바꾸며, 이름은 키체인에도 저장한다. 구현할 때 아래를 확인하기를 권한다.

1. **HTML을 받지 않는 경로.** `get_material_text`가 캐시에서 바로 답하면 요청이 없고(`tools/materials.py:156`), `fetch_ical`은 HTML이 아니다. 키체인에 저장된 이름이 없으면 가리지 못한다. 이름을 `scrub_obj`가 부를 때 키체인에서 읽게 하고, 처음 로그인할 때(`interactive_login`) 저장한다.
2. **표기 변형.** 다음 변형을 모두 다뤄야 한다. 띄어쓰기(`홍 길동`), 영문(`Gildong Hong`, `HONG GILDONG`, `Hong Gil-dong`), 성만 쓰거나 이름만 쓴 경우(`길동 학생`, `홍OO`). 영문 이름은 헤더에 없을 수 있으니, 강좌 언어가 영어인 화면(`en_*` 픽스처)의 헤더도 확인한다.
3. **두 글자 이름의 오탐.** 이름이 일반 단어와 겹치면 본문 단어를 망가뜨린다(예: `이준`이 `기준이준수`에 들어간 경우). 앞뒤가 한글이면 바꾸지 않는 경계 조건을 둔다. 그래도 남는 오탐은 받아들이고 문서에 적는다.
4. **헤더 텍스트 형식.** `h4` 안에 이름 말고도 학번, 역할, 학과가 붙어 있을 수 있다. 그대로 저장하면 이름이 하나도 가려지지 않는다. 공백과 괄호로 잘라 이름만 남기고, 빈 문자열이나 한 글자는 저장하지 않는다.
5. **오류 메시지 경로.** `gachon_tool`은 정상 반환값만 `scrub_obj`에 통과시킨다(`tools/_common.py:49-56`). 지금은 `user_message`가 고정 문장이라 괜찮다. 앞으로 메시지에 페이지 텍스트를 넣는 일이 없도록 테스트로 고정한다.
6. **지우기와 계정 전환.** `store.clear()`는 지금 키 두 개만 지운다(`auth/store.py:34-38`). 이름 키도 지워야 한다. 다른 계정으로 로그인하면 덮어써야 한다.
7. **파일명·학번은 범위 밖.** 이 설계는 이름만 다루므로 M4·M5가 따로 필요하다. `MaterialText.name`과 `list_folder`의 파일 이름에도 `scrub_obj`가 적용되는지 테스트한다. 반환 모델 전체를 통과시키므로 적용될 것으로 보이지만 테스트로 고정한다.

### L6. `scrub` 정규식이 놓치는 형식 (Low)

로컬 실행 결과:

| 입력 | 결과 |
|---|---|
| `010-1234-5678`, `01012345678`, `010 1234 5678` | 가려짐 |
| `010.1234.5678` | **그대로** |
| `+82 10-1234-5678` | **그대로** |
| `2001:db8::1` (IPv6) | **그대로** |
| `someone@example.com` | 그대로(이메일 검사 없음) |

```diff
-_PHONE_RE = re.compile(r"(?<!\d)01[016789][- ]?\d{3,4}[- ]?\d{4}(?!\d)")
+_PHONE_RE = re.compile(
+    r"(?<!\d)(?:\+?82[- .]?1|01)[016789][- .]?\d{3,4}[- .]?\d{4}(?!\d)"
+)
+_EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
```

학생 이메일은 가리고 교수 이메일은 남기려면 강좌 교수 목록과 대조해야 한다. 처음에는 모든 이메일을 가리는 쪽이 단순하다.

## 5. 강의자료 원칙 (ADR 0001)

### 확인함
- **뷰어 우회 없음.** `doc.coursemos.co.kr`로 가는 리다이렉트는 호스트 검사에서 막히고, `download_ubfile`이 이를 `DownloadNotAllowedError`로 바꾼다(`materials/fetch.py:58-60`). OCR, 이미지, 뷰어 API 코드는 없다.
- **pluginfile 경로 제한.** `mod_folder/content`와 `mod_ubboard/attachment`만 받는다. `..`나 `%2e%2e`로 `assignsubmission_file`로 넘어가는 입력은 `norm != raw_path` 검사에서 막힌다(로컬 실행으로 확인).
- **첨부 응답만 받는다.** HTML이거나 `Content-Disposition: attachment`가 아니면 거부한다(`materials/fetch.py:45-49`).
- **한 건씩.** 일괄 다운로드 도구가 없다. VOD는 다루지 않는다.
- **크기 제한.** `Content-Length`와 실제 스트리밍 바이트를 모두 50MB와 비교한다(`http.py:362-372`).
- **캐시 권한.** 디렉터리는 `0700`, 파일은 `O_CREAT … 0o600`으로 만든다(`materials/cache.py:35-41`, `84-89`). 위치는 `platformdirs.user_cache_dir`(저장소 밖)이다.

### M1. 다운로드 허용 여부를 클라이언트가 확인하지 않는다 (Medium)

ADR 0001 결정 1은 "학교 뷰어가 다운로드 버튼을 보여 주는 파일만 `download.php`로 받는다"이다. '결과' 절에는 "다운로드 버튼이 없는 경우를 기본으로 '허용 안 됨'으로 처리한다"고 적혀 있다. 그런데 구현(`tools/materials.py:158-164` → `materials/fetch.py:52-61`)은 뷰어를 보지 않고 `download.php`를 바로 호출한다. 그리고 서버가 HTML을 주거나 외부로 리다이렉트할 때만 "허용 안 됨"으로 판단한다.

조사 문서는 다운로드가 꺼진 파일에서 `download.php`가 어떻게 동작하는지 **확인하지 못했다**고 적었다(§6 108행, §11 185행). 뷰어 스크립트(`setDownloadButton`)가 버튼을 숨길 뿐이고 `download.php`가 권한을 따로 검사하지 않는다면, 지금 코드는 교수가 다운로드를 끈 자료도 받는다. 이는 학교의 보호조치를 우회하지 않겠다는 ADR의 핵심 약속을 어기게 되고, 학교 협의에서 가장 문제 될 부분이다. `tests/fixtures/materials/ubfile_view.html`에는 `download`나 `btn-download` 문자열이 없어서, 지금 픽스처로는 이 신호를 검사할 수도 없다.

**재현**(서버가 다운로드 꺼진 파일도 내준다고 가정)

```python
async def test_disabled_material_is_still_downloaded(respx_mock):
    # 뷰어에는 다운로드 URL이 없지만 download.php는 파일을 준다
    respx_mock.get(url__startswith=f"{BASE}/local/ubdoc/download.php").mock(
        return_value=httpx.Response(200, content=PDF_BYTES, headers={
            "content-type": "application/pdf",
            "content-disposition": 'attachment; filename="a.pdf"'}))
    result = await call_tool("get_material_text", {"cmid": 1})
    assert result["allowed"] is True     # 지금은 이렇게 된다. ADR대로라면 False여야 한다
```

**수정안**
1. `download.php`를 부르기 전에 사이버캠퍼스의 뷰어 진입 페이지(`/local/ubdoc/?id={cmid}&tp=m&pg=ubfile`, 같은 호스트)를 GET한다. 다운로드 URL(`download.php` 링크나 스크립트 변수)이 있을 때만 받는다. 없거나 판단할 수 없으면 `DownloadNotAllowedError`. 요청이 한 번 늘지만 정책상 필요하다.
2. 실사이트에서 다운로드가 켜진 자료와 꺼진 자료의 뷰어 HTML을 각각 한 번씩 익명화해 픽스처로 남긴다. 오케스트레이터가 사용자 세션으로 할 일이다.
3. 그 전까지는 README와 도구 설명에 "다운로드 허용 여부는 서버 응답으로만 판단한다"고 적는다.

```diff
 async def download_ubfile(client: CyberCampusClient, cmid: int) -> Download:
+    viewer = await client.get_html("/local/ubdoc/", {"id": cmid, "tp": "m", "pg": "ubfile"})
+    if not parse_ubdoc_download_allowed(viewer):   # parsers/materials.py에 추가
+        raise DownloadNotAllowedError()
     try:
         download = await client.get_download(
```

### L2. 리다이렉트 대상에는 pluginfile 허용 정규식을 적용하지 않는다 (Low)
`download_url`은 처음 URL만 `check_material_url`로 검사한다(`materials/fetch.py:64-66`). 리다이렉트 대상은 `_check_url`, 즉 호스트와 차단 목록만 거친다(`http.py:322`). 서버가 `mod_folder` URL을 `assignsubmission_file` URL로 리다이렉트하면 따라간다. 서버를 신뢰한다는 전제에서는 위험이 낮다. `get_download(…, check=check_material_url)`처럼 대상 검사 함수를 넘길 수 있게 하면 막힌다. M2의 허용 목록을 만들면 함께 해결된다.

### L4. 캐시 수명과 범위 (Low)
- **TTL은 같은 키를 다시 읽을 때만 적용된다**(`materials/cache.py:63-70`). 한 번 읽고 다시 요청하지 않은 자료는 `cache clear` 전까지 영원히 남는다. README(64행)와 도구 설명의 "7일 동안 둔다"와 다르다.
- **원본 `.bin`이 쓰이지 않는데 저장된다**(`materials/cache.py:80`). `load`는 `.json`만 읽는다. 원본 강의자료 사본을 둘 이유가 없으므로 데이터 최소화 원칙(§3-5)에 어긋난다.
- **`gachon-mcp logout`이 캐시를 지우지 않는다**(`cli.py:28-33`). 또 캐시가 있으면 로그인하지 않아도 자료 본문을 돌려준다. PC를 같이 쓰는 경우에 문제가 된다.
- 키가 `ubfile:{cmid}`라 계정을 바꿔도 캐시를 같이 쓴다(Info).

```diff
 def save(key: str, raw: bytes, material: CachedMaterial) -> None:
     d = _dir()
-    _write(d / f"{key}.bin", raw)
+    _sweep(d)                                   # 만료 파일 일괄 삭제
     _write(d / f"{key}.json", json.dumps(material.model_dump(), ensure_ascii=False).encode())
+
+def _sweep(d: Path) -> None:
+    for p in d.glob("*.json"):
+        if not _fresh(p):
+            _remove(p.stem)
```

`_cache_clear`를 `_logout`에서도 부르고, `load()`를 부를 때도 `_sweep`을 실행한다.

### L7. 압축 폭탄 (Low)
`get_material_text(url=…mod_ubboard/attachment…)`는 다른 학생이 게시판에 올린 첨부도 받는다(M3). 50MB짜리 DOCX/PPTX 안에 수 GB로 풀리는 XML을 넣으면 `python-docx`/`python-pptx`가 메모리를 다 쓴다(`materials/extract.py:143-176`). 파싱하기 전에 `zipfile.ZipFile(...).infolist()`의 `file_size` 합계가 예를 들어 200MB를 넘으면 거부한다.

```diff
+_MAX_UNZIPPED = 200 * 1024 * 1024
+
+def _check_zip(data: bytes) -> None:
+    with zipfile.ZipFile(io.BytesIO(data)) as zf:
+        if sum(i.file_size for i in zf.infolist()) > _MAX_UNZIPPED:
+            raise GachonError("압축을 풀면 너무 큰 파일이라 읽지 않습니다.")
```

## 6. 자원과 부하

### 확인함
- **속도 제한.** 이벤트 루프당 limiter 하나로 동시성 1, 시작 간격 1초를 지킨다(`http.py:120-147`). 리다이렉트 hop마다 `wait`을 부르고(`http.py:302`), `fetch_ical`도 같은 limiter를 쓴다(`http.py:410-412`). 클라이언트 인스턴스가 여러 개여도 limiter는 공유된다.
- **`list_todo` 상한.** iCal 1회, 일정 페이지 1회, 과제 페이지 최대 `MAX_CHECKS=20`회다(`tools/deadlines.py:35`, `134`). 최악이면 약 22초 동안 22번 요청한다. `days`는 1~60으로 자른다.
- **리다이렉트.** 최대 5회다(`http.py:39`, `324`). `fetch_ical`은 리다이렉트를 따라가지 않는다.
- **다운로드.** 50MB 상한이다.
- **백그라운드 폴링 없음.** 서버가 시작될 때 요청하지 않는다.

### L3. HTML 응답 크기 상한과 전체 timeout이 없다 (Low)
`get_html`은 `stream=False`로 본문을 모두 메모리에 읽는다(`http.py:343-345`). `fetch_ical`도 그렇다(`http.py:414`, `421`). `TIMEOUT_S=20`은 httpx에서 connect, read, write, pool **단계별** 시간이라, 조금씩 계속 보내는 응답은 끝없이 받을 수 있다. 상대가 학교 서버라 위험은 낮다. 수정안: `get_html`도 `stream=True`로 받아 5MB 상한을 두고, `asyncio.timeout(60)`으로 전체 시간을 제한한다.

### I3. 속도 제한 하한과 다중 프로세스 (Info)
- `GACHON_MCP_MIN_INTERVAL`로 간격을 0.5초까지 줄일 수 있다(`config.py:16-31`). 의도된 설정이지만 README에 "기본값을 유지하라"고 적기를 권한다.
- limiter는 프로세스 안에서만 공유된다. Claude Desktop과 Claude Code처럼 MCP 클라이언트가 둘이면 서버 프로세스도 둘이고, 실제 부하는 두 배가 된다. 정말 필요해지면 캐시 디렉터리의 파일 잠금으로 프로세스 사이에서도 공유할 수 있다.

### I4. 게시글을 열면 '읽음' 상태가 바뀐다 (Info)
조사 문서 147행에 따르면 `ubboard_read` 쿠키나 서버 기록 때문에 `get_notice`를 부르면 사용자의 "읽음" 상태와 조회수가 바뀔 수 있다. 쓰기 요청은 아니지만 부수효과다. 도구 설명에 한 줄 적기를 권한다.

## 7. 의존성과 공급망

### 확인함
- **라이선스.** 런타임 의존성 전체(전이 의존성 포함, macOS 기준 48개)를 `importlib.metadata`로 확인했다. AGPL과 GPL은 없다. 대부분 MIT, BSD, Apache-2.0이고, 그 밖에 `certifi`(MPL-2.0), `typing-extensions`·`greenlet`(PSF), `pillow`(MIT-CMU)가 있다. `pypdfium2`가 묶어 오는 PDFium은 BSD-3/Apache-2.0이다. Linux에서만 설치되는 `SecretStorage`·`jeepney`(keyring)는 BSD/MIT다.
- **버전 고정.** `uv.lock`이 커밋돼 있고 sha256 해시가 925개 있다. CI는 `uv sync --locked`로 설치한다(`.github/workflows/ci.yml:20`).
- **Playwright.** `headless=False`로 띄운다(`auth/browser_login.py:123-124`). `launch()`에 `user_data_dir`이 없고 `browser.new_context()`를 쓰므로 영속되지 않는 임시 프로필이다(`183`행). 시스템 Chrome/Edge 채널을 써도 사용자의 기본 프로필을 열지 않는다. 쿠키는 도메인이 `cyber.gachon.ac.kr`과 정확히 같은 `MoodleSession`만 꺼낸다(`62-73`행). 로그인이 끝나거나 실패하면 컨텍스트와 브라우저를 닫는다.
- **stdio만 쓴다.** mcp가 `uvicorn`·`starlette`를 끌어오지만, 서버는 `run("stdio")`만 부른다(`server.py:51`). HTTP 포트를 열지 않는다.
- `httpx2`·`httpcore2`는 `mcp 2.3.0`의 의존성이다. 메타데이터상 출처는 `github.com/pydantic/httpx2`다. 이 프로젝트 코드는 이 패키지를 쓰지 않는다.

### L8. 하한만 있는 버전 지정 (Low)
`pyproject.toml`의 런타임 의존성은 `mcp`를 빼면 모두 `>=`만 있다. README가 안내하는 `uvx`/`pip` 설치는 `uv.lock`을 쓰지 않으므로, 설치하는 날의 최신 버전을 받는다. 특히 `pypdfium2`, `python-pptx`, `python-docx`, `icalendar`, `selectolax`는 신뢰할 수 없는 입력을 파싱하는 라이브러리라, 메이저 버전이 바뀌면 동작이 크게 달라질 수 있다. 메이저 상한(`<6`, `<2` 등)을 두거나 README에 `uv tool install --locked`처럼 lock을 따르는 설치법을 먼저 적기를 권한다. `pyproject.toml`은 계약 파일이다.

### I5. 예상하지 못한 예외의 traceback이 stderr에 남는다 (Info)
MCP SDK는 `GachonError`가 아닌 예외의 traceback을 stderr에 ERROR로 남긴다. MCP 클라이언트는 이를 로그 파일로 저장한다. 예를 들어 반환 모델 검증이 실패하면 pydantic `ValidationError`의 `input_value`에 페이지 텍스트가 일부 들어간다. 쿠키나 토큰이 들어가는 경로는 찾지 못했다. 다만 페이지 텍스트에는 이름이 있을 수 있으므로, `gachon_tool`에서 그 밖의 예외를 잡아 타입 이름만 로그로 남기는 방법을 검토할 만하다.

### I6. 세션이 만료돼 SSO로 리다이렉트되면 "다운로드 허용 안 됨"으로 보인다 (Info)
`download_ubfile`은 `BlockedPathError`를 모두 `DownloadNotAllowedError`로 바꾼다(`materials/fetch.py:58-60`). 세션이 만료되어 `sso.gachon.ac.kr`로 리다이렉트되는 경우도 "허용 안 됨"으로 안내된다. Moodle은 보통 `/login/index.php`로 먼저 보내므로 드물다. 리다이렉트 대상이 SSO 호스트면 `SessionExpiredError`로 바꾸기를 권한다.

### I7. 문서 위치 (Info)
`docs/reviews/`는 AGENTS.md §6의 문서 구조에 없다. 이 리뷰를 계속 둘 거라면 §6에 `reviews/  # 날짜를 붙인 독립 리뷰 기록`을 추가한다. 이 리뷰는 파일 하나만 바꾸도록 범위가 정해져 있어서 AGENTS.md는 고치지 않았다.

## 부록: 확인 방법

- 경로 정책: 위 M2와 L1의 입력 목록을 `check_path_allowed`와 `check_material_url`에 직접 넣어 결과를 표로 정리했다.
- 로그: 루트 로거를 DEBUG로 두고 respx로 모킹해 `fetch_ical`과 `get_html`을 실행했다(§2).
- 출력 속 비밀값: `sesskey`가 있는 픽스처 두 개로 파서 출력 JSON을 만들어 문자열을 검색했다(§2).
- 라이선스: `uv tree --no-dev`의 전체 패키지를 `importlib.metadata`로 조회했다(§7).
- `uv run pytest`: 리뷰 전후 모두 통과(코드 변경 없음).
