# 사이버캠퍼스 사이트 구조 조사

조사일: 2026-12-14. 학생 본인 계정으로 로그인한 브라우저 세션(Orca 내장 브라우저)에서 본인이 볼 수 있는 화면만 읽었다.
원본 캡처는 `.private/site/`에만 있다. 이 문서의 ID, 이름, 토큰은 모두 자리표시자다.

## 1. 요약

- 사이버캠퍼스는 **Moodle 2.9**(2015년 버전) 기반에 UBION 자체 모듈과 자체 UI(`lxp-*`, `csms-*`)를 얹은 시스템이다. 근거는 AJAX 오류의 도움말 링크(`docs.moodle.org/29/...`)다.
- 최신 Moodle 웹서비스 함수가 없고, 학생 계정에는 "보안 키(토큰)" 메뉴가 없다. **주된 수집 경로는 로그인 세션 + 서버가 그린 HTML 파싱**이다.
- 마감 일정은 **iCal 내보내기 URL**로 HTML 없이 가져올 수 있다. 다만 이 URL은 개인 토큰이 들어간 비밀정보다.
- 전체 강좌 공지를 모아 보는 페이지(`mod/ubboard/my.php`)가 있다. "새 공지" 기능은 이 페이지 하나로 만들 수 있다.
- **학교 공지 「외부 AI 학습 서비스(GPAI 등) 학교 계정 입력 금지 안내」(2026-11-06)를 확인했다.** §9에 정리했다.

## 2. 주요 URL 지도

| 용도 | URL | 비고 |
|---|---|---|
| 홈(대시보드) | `/` | 강좌 목록, 예정된 할일(2주), 알림, 공지 블록 |
| 나의 강좌 | `/local/ubion/user/` | 학기별 강좌 목록 |
| 강좌 | `/course/view.php?id={courseId}` | 주차별 구성 |
| **전체 강좌 공지 모아보기** | `/mod/ubboard/my.php?page={n}` | 번호, 제목(`[과목명 (학수번호_분반)] 제목`), 작성자, 작성일, 조회수. 검색 폼: `keyfield`, `keyword`, `ls`(페이지 크기), `mc` |
| 게시판 목록 | `/mod/ubboard/view.php?id={cmid}` | 과목공지, 질의응답 등 |
| 게시글 | `/mod/ubboard/article.php?id={cmid}&bwid={articleId}` | §4 |
| 과제 | `/mod/assign/view.php?id={cmid}` | §5 |
| 강의자료 | `/mod/ubfile/view.php?id={cmid}` → `/mod/ubfile/viewer.php?id={cmid}` → `/local/ubdoc/?id={cmid}&tp=m&pg=ubfile` | §6. 외부 문서 뷰어로 열리고, 뷰어의 "Down" 버튼이 원본을 준다 |
| 강의자료 원본 | `/local/ubdoc/download.php?id={cmid}&tp=m&pg=ubfile` | 세션 인증, `Content-Disposition: attachment`. 뷰어가 다운로드를 허용한 파일만 |
| 폴더 | `/mod/folder/view.php?id={cmid}` | 파일 목록 트리. 각 파일은 `pluginfile.php/{contextId}/mod_folder/content/0/{파일명}?forcedownload=1`로 바로 다운로드 |
| VOD | `/mod/vod/view.php?id={cmid}` | 학습 기간, 출석 인정 기한 |
| VOD 목록 | `/mod/vod/index.php?id={courseId}` | 주차, 이름, 설명 |
| **학습 진도(VOD 출석)** | `/report/ubcompletion/progress.php?id={courseId}` | §7. 개인정보 포함 |
| 퀴즈 | `/mod/quiz/view.php?id={cmid}` | 시작·종료 일시, 허용 시도 수, 채점 방식, 응시 가능 여부 문구 |
| 퀴즈 목록 | `/mod/quiz/index.php?id={courseId}` | 주차, 이름, 마감, 성적 |
| 성적 | `/grade/report/user/index.php?id={courseId}` | 항목, 가중치, 점수, 범위, 백분율, 피드백 |
| 강의계획서 | `/local/ubion/setting/syllabus.php?id={courseId}` | |
| 예정된 일정 | `/calendar/view.php?view=upcoming` | 과제, VOD, 퀴즈 마감 |
| 월별 일정 | `/calendar/view.php?view=month&cal_m={m}` | |
| **iCal 내보내기** | `/calendar/export_execute.php?preset_what=all&preset_time=recentupcoming&userid={userId}&authtoken={REDACTED}` | 일정 페이지에 링크가 있다. 세션 없이 동작하는 개인 토큰 URL이므로 키체인에 저장해야 한다 |
| 알림 | `/local/ubnotification/` | "새 과제가 등록되었습니다" 등 |
| 메시지 | `/local/ubmessage/` | |
| 비교과·온라인 수료과정 | `/local/ubeclass/my.php`, `/local/ubonline/my.php` | |

## 3. 강좌 페이지 구조

- 강좌 형식은 `format-ubsweeks`(UBION 주차 형식)이다. 확인한 강좌 8개 모두 섹션이 17개였다. 0번은 강좌 개요, 1~16번은 주차다.
- 섹션: `li.section#section-{n}`. 제목은 `.sectionname`(예: `3주차 [9월15일 - 9월21일]`), 주차별 텍스트 공지는 `.summary`다(예: "수업시간에 기말고사").
- 현재 주차 섹션이 맨 위에 한 번 더 나온다. 중복을 제거해야 한다.
- 활동: `li.activity.modtype_{type}#module-{cmid}`. 이름은 `.instancename`, 부가정보(기간, 크기, 길이, 설명)는 `.displayoptions` / `.text-ubstrap` / `.contentafterlink`에 있다.

### 활동 유형 (강좌 8개 집계)

| 유형 | 의미 | 부가정보 예 |
|---|---|---|
| `ubboard` | 게시판 (과목공지, 질의응답) | — |
| `ubfile` | 강의자료 파일 | `815.3KB` |
| `assign` | 과제 | `2026-09-10 00:00:00 ~ 2026-09-18 00:00:00` |
| `vod` | 동영상 강의 | `2026-09-15 00:00:00 ~ 2026-09-28 23:59:59 (지각 : 2026-10-05 23:59:59), 01:22:10` |
| `quiz` | 퀴즈 | 응시 기간 |
| `zoom` | 실시간 수업 | 회차 제목 |
| `url` | 외부 링크 | 설명문에 공지성 텍스트가 들어가는 경우가 있다 |
| `label` | 본문 텍스트 블록 | **텍스트 공지가 들어가는 주요 위치** |
| `folder` | 파일 묶음 | 하위 파일 목록 |
| `feedback` | 설문 | |

→ "주차별 텍스트 공지"는 세 곳에 흩어져 있다: 섹션 `.summary`, `label` 활동, `url`/기타 활동의 설명문.

## 4. 게시글(ubboard) 구조

- 컨테이너는 `.ubboard_view`다.
- 제목: `.subject h3`, 작성자: `.writer`, 작성일: `.date`, 본문: `.content .text_to_html`
- 첨부: `.files a[href*="pluginfile.php/{contextId}/mod_ubboard/attachment/{articleId}/{파일명}"]`
- 하단에 이전글과 다음글 링크가 있다.

## 5. 과제(assign) 구조

- 상태 영역은 UBION UI다: `.lxp-box > .lxp-info-box > .lxp-info > .lxp-info-items`. 각 항목은 `<div>라벨</div><div>값</div>` 쌍이다. 바깥에 표준 Moodle 클래스 `div.submissionstatustable`이 함께 붙어 있다.
- 과제 6건을 상태별로 비교했다(한국어 강좌 3건, 영어 강좌 3건).

| 항목 (ko / en) | 값 예 | 언어와 무관한 단서 |
|---|---|---|
| 시도 수 / Attempt number | `시도 1 (20 시도가 허용됩니다.)` | — |
| 제출 여부 / Submission status | `제출 완료`, `Submitted for grading`, `No attempt` | 제출: `csms-chips-status-dot-complete`, 미제출: `csms-chips-status-dot` |
| 채점 상황 / Grading status | `채점됨`, `채점되지 않음`, `Graded` | 채점됨: 셀 클래스 `submissiongraded` |
| 종료 일시 / Due date | `2026-12-08 22:00` | 형식 `YYYY-MM-DD HH:MM` |
| 마감까지 남은 기한 / Time remaining | `4 시간 26 분`, `과제 제출이 1 일 빨랐습니다.`, `Assignment is overdue by: 17 days 19 hours` | 조기 제출: `earlysubmission`, 마감 경과: `overdue` (셀 클래스) |
| 최종 수정 일시 / Last modified | `2026-12-03 08:35`, `-` | — |
| 첨부파일 / File submissions | 파일명과 크기 | — |
| 직접 작성 | 온라인 텍스트 제출 본문 | — |
| 그룹 / Group | `Team1` | 팀 과제에만 나온다 |
| 채점 일시, 채점자, 피드백 / Graded on, Graded by, Feedback comments | 루브릭 점수와 코멘트 | 채점 후에만 나온다 |

- **파싱 전략:** 제출 여부, 채점 여부, 조기 제출, 마감 경과는 클래스로 판정한다. 마감 일시는 값의 날짜 형식으로 읽는다. 라벨은 위 표의 한·영 사전으로 보조한다. 지각 제출의 클래스(Moodle 표준은 `latesubmission`)는 해당 사례를 아직 만나지 못했다.
- **채점자용 화면이 섞일 수 있다.** 한 과제(`기말 고사 점수 개별 공지`)는 학생 상태 대신 `대상자 수`, `과제 제출한 대상자 수`, `채점이 필요한 제출물`과 "과제 제출 내역 다운로드" 버튼을 보여 줬다. 원인은 **사용자가 그 강좌의 조교**라서다(사용자 확인). 한 계정이 강좌마다 학생 또는 조교 권한을 가질 수 있으므로, MCP는 강좌별로 화면 유형(학생용 상태 / 채점자용 요약)을 구분해야 한다. 채점자용 화면에서는 요약 수치만 쓰고, **다른 학생의 제출물 목록(`action=grading`), 제출물 다운로드, 성적 입력 기능에는 접근하지 않는다.**
- 과제 설명은 `#intro`에 있다. 설명 본문에 마감일이 따로 적혀 있는 경우도 있다.
- 제출물 파일명에 학번과 이름이 들어가는 경우가 많다. **픽스처를 만들 때 반드시 익명화해야 한다.**

## 5-1. 퀴즈와 성적

- 퀴즈 상세(`mod/quiz/view.php`)는 표 없이 텍스트로 나온다: 소개, Start Date, End Date, 허용 시도 수, 채점 방식, 그리고 "응시할 수 없는 퀴즈입니다" 같은 상태 문구. 응시 기록이 있을 때의 시도 요약 표는 확인하지 못했다(조사한 퀴즈에는 응시 기록이 없었다).
- 강좌별 퀴즈 목록(`mod/quiz/index.php`)의 `generaltable`이 주차, 이름, 마감, 성적을 한 번에 준다. 퀴즈 상세보다 이 페이지가 효율적이다.
- 성적(`grade/report/user/index.php`)은 표준 Moodle `user-grade` 표다: 항목, 가중치, 점수, 범위, 백분율, 피드백, 기여도.

## 6. 강의자료(ubfile) 뷰어

- `viewer.php`는 `/local/ubdoc/`으로 리다이렉트된다. 이 페이지가 **Coursemos 외부 문서 변환 서버** `doc.coursemos.co.kr/view/v1/viewer/doc.html?fn={hash}&rs=/gachon/{n}/{hash}&rmn={파일명}`을 iframe으로 띄운다. 뷰어 스크립트는 `ubdoc.api.coursemos.co.kr`에서 온다.
- 바깥 페이지(`ubfile/view.php`, `local/ubdoc/`)에는 다운로드 링크가 없다. **뷰어 안에 "Down"과 "Print" 버튼이 있다.**
- 뷰어는 페이지를 이미지로 보여 준다(텍스트 레이어 없음).
- "Down" 버튼(`#btn-download`)은 사이버캠퍼스의 `/local/ubdoc/download.php?id={cmid}&tp=m&pg=ubfile`로 연결된다. 세션 쿠키로 요청하면 `200 application/pdf`, `Content-Disposition: attachment`로 원본이 온다. 크기는 화면 표시와 일치했다.
- 뷰어 스크립트(`setDownloadButton`)는 다운로드 URL이 없으면 버튼을 숨긴다. **파일별로 다운로드가 꺼져 있을 수 있다.**
- 게시판 첨부(`pluginfile.php/{contextId}/mod_ubboard/attachment/{articleId}/{파일명}`)는 직접 다운로드 링크다.
- **`folder` 활동은 뷰어를 거치지 않는다** (머신러닝 강좌 2주차에서 확인).
  - `mod/folder/view.php?id={cmid}`의 `#intro`에 설명이 있고, `.foldertree`(YUI 트리)에 파일 목록이 있다. 트리라서 하위 폴더가 있을 수 있다.
  - 파일 링크: `/pluginfile.php/{contextId}/mod_folder/content/0/{파일명}?forcedownload=1`
  - 세션으로 요청하면 `200 application/pdf`, `Content-Disposition: attachment`로 원본이 바로 온다.
  - 한 강좌 안에서 `ubfile`(뷰어 경유)과 `folder`(직접 다운로드)가 섞여 쓰인다. 자료 수집은 두 경로를 모두 지원해야 한다.
- 결론: 학교가 공식으로 주는 다운로드 경로가 있으므로 뷰어를 우회하거나 역분석할 필요가 없다. 강의자료 본문 제공 방식은 `docs/decisions/0001-lecture-material-content.md`에 정했다.

## 7. 학습 진도(VOD 출석) 페이지와 개인정보

- `report/ubcompletion/progress.php`의 `user_progress` 표: 주차, 자료(VOD 이름), 출석 인정 요구 시간, 실제 인정 시간, 상세(시청 횟수)
- 상세 표(`progress_detail`)에는 시청 시작·종료 시각, 재생 시간, **IP 주소와 기기 종류**, 내부 트래킹 값이 있다.
- **페이지 맨 위 표에 본인 학번, 이름, 휴대폰 번호가 나온다.** MCP는 이 표와 IP 열을 반드시 버리고 주차별 요구·인정 시간만 넘긴다.

## 8. API 경로 검증

| 경로 | 결과 | 의미 |
|---|---|---|
| 페이지 로드 중 네트워크 | 문서 요청과 Google Analytics만 있고 AJAX 호출은 없다 | 화면은 모두 서버에서 HTML로 그린다 |
| `/lib/ajax/service.php` + 세션 sesskey로 `core_course_get_enrolled_courses_by_timeline_classification` 호출 | `invalidrecord` (external_functions에 없음), 도움말 링크 `docs.moodle.org/29` | Moodle 2.9라서 3.x 이후 함수가 없다 |
| `/user/preferences.php` | "보안 키" 메뉴가 없다 | 학생은 웹서비스 토큰을 직접 관리할 수 없다 |
| `/webservice/rest/server.php` | 엔드포인트는 존재한다 (2026-12-14 사전 조사) | 공식 코스모스 앱용으로 보인다. 앱 토큰 발급 경로는 시험하지 않았다 |

→ **결론:** 1차 구현은 "세션 쿠키 + HTML 파싱"으로 한다. 마감 일정은 iCal로 보완한다. 모바일 앱 토큰 경로는 mcp4lms 차단 사례와 §9 공지를 고려해 쓰지 않는다.

### iCal 피드

- 쿠키 없이 요청해도 `200 text/calendar; charset=utf-8`을 돌려준다. URL의 `authtoken`만으로 인증되므로 비밀정보로 다룬다.
- 필드: `UID`, `SUMMARY`, `DESCRIPTION`, `CLASS`, `LAST-MODIFIED`, `DTSTAMP`, `DTSTART`, `DTEND`, `CATEGORIES`
- `preset_time=recentupcoming`은 이벤트 4개, `monthnow`는 7개였다. 과제 마감, zoom 회차, 강좌 일정이 들어 있다.
- **제출 여부는 없다.** "남은 할 일"을 만들려면 iCal 마감 목록과 과제 페이지의 제출 여부를 합쳐야 한다.
- 일정 페이지의 "예정된 할일"에 보이던 온라인 수료과정 VOD 일정은 `recentupcoming` 결과에 없었다. VOD와 퀴즈 마감이 iCal에 빠질 수 있으므로 VOD·퀴즈 목록 페이지로 보완한다.

### 세션

- 세션 쿠키 `MoodleSession`은 브라우저 세션 쿠키다(만료 시각 없음). `HttpOnly`와 `Secure` 속성이 없다.
- 서버 쪽 유휴 만료 시간은 이번 조사로 측정하지 못했다.
- 로그인되지 않은 요청은 `303 → /login/index.php`로 리다이렉트된다. MCP는 이 리다이렉트로 세션 만료를 감지하고 재로그인을 안내한다.
- `ubboard_read` 쿠키(1일)가 게시글 읽음 상태를 추적한다. MCP가 글을 열면 사용자의 "읽음" 상태가 바뀔 수 있다.

### 표시 언어

- 조사 도중 사이트 표시 언어가 한국어에서 영어(`<html lang="en">`)로 바뀌어 있었다. 원인은 확인하지 못했다.
- 라벨 문자열("제출 여부", "Quiz closes" 등)에 기대는 파서는 언어에 따라 깨진다. **클래스와 구조 기반 셀렉터를 우선하고**, 라벨이 꼭 필요하면 한국어와 영어 사전을 함께 둔다.

## 9. 학교 공지: 외부 AI 학습 서비스 학교 계정 입력 금지

- 게시: 사이버캠퍼스 전체 공지, 원격교육운영지원센터, 2026-11-06 (조회수 약 5,000)
- 요지: 일부 외부 AI 학습 서비스(GPAI 등)가 학교 계정(ID/PW)을 입력받아 **자동 로그인한 뒤 강의자료, 게시판 첨부파일, VOD 등을 무단으로 수집**했다. 이 서비스들은 **학교와 협의 없이** 운영되며, 비밀번호가 외부 업체 서버에 저장되어 포털·학사 계정까지 노출될 수 있다. 외부 서비스에 계정을 입력해 생기는 계정 도용, 개인정보 유출, **강의자료 반출** 피해는 학교가 보호하지 않는다.
- 이 프로젝트와의 관계:
  - 해당하지 않음: 비밀번호를 받지 않고, 외부 서버에 저장하지 않으며, 로컬에서만 실행한다.
  - 겹침: 자동 조회라는 기능, 학교와 협의하지 않았다는 상태.
  - 회색지대: 강의자료 본문이 LLM 제공자에게 전달된다.
- 판단: 본인용 사용은 위험이 낮다. **오픈소스로 공개하기 전에 학교(원격교육운영지원센터, 교수학습개발센터)와 협의**하는 것을 필수 조건으로 한다.

## 10. 설계에 대한 시사점

1. **인증:** 사용자가 브라우저에서 SSO로 로그인하고, 세션 쿠키(`MoodleSession`)를 키체인에 저장한다. 세션 만료를 감지하고 재로그인을 안내해야 한다.
2. **파서 계층:** Moodle 표준 마크업과 UBION 자체 마크업(`ubsweeks`, `ubboard_view`, `lxp-info-items`)이 섞여 있다. 페이지 유형별로 파서를 분리하고 셀렉터는 상수로 관리한다. 다른 Coursemos 학교로 일반화할 때 이 계층만 바꾸도록 한다.
3. **도구 후보:**
   - `list_courses`: 홈 또는 나의 강좌
   - `get_course_outline(courseId)`: 주차, 텍스트 공지, 활동 목록
   - `list_notices(since?, course?)`: `ubboard/my.php`
   - `get_notice(articleId)`: 본문과 첨부 목록
   - `list_deadlines(range)`: iCal 또는 upcoming 페이지
   - `get_assignment(cmid)`: 설명, 제출 여부, 남은 기한
4. **요청 최소화:** `ubboard/my.php`와 iCal만으로 "새 공지"와 "다가오는 마감"을 처리하고, 강좌 상세는 요청할 때만 연다.
5. **제외:** VOD 다운로드와 STT, 첨부파일 일괄 다운로드, 참여자 목록, 다운로드가 꺼진 자료의 우회 추출
6. **추가 도구 후보:** `get_progress(courseId)`(VOD 출석, 개인정보 제거), `list_quizzes(courseId)`, `get_grades(courseId)`, `get_material_text(cmid)`(ADR 0001)
7. **개인정보 필터:** 학번, 이름, 휴대폰 번호, IP 주소가 나오는 표는 파서 단계에서 버린다. 출력 전에 한 번 더 패턴을 검사하는 안전망을 둔다.

## 11. 남은 확인 사항

- [ ] 응시 기록이 있는 퀴즈의 시도 요약 표 구조
- [ ] 서버 쪽 세션 유휴 만료 시간
- [ ] 표시 언어가 바뀐 원인과 고정 방법
- [ ] 다운로드가 꺼진 자료에서 뷰어와 `download.php`가 실제로 어떻게 동작하는지 (해당 자료를 아직 만나지 못했다)
