# 사이버캠퍼스 사이트 구조 조사

조사일: 2026-12-14. 학생 본인 계정으로 로그인한 브라우저 세션(Orca 내장 브라우저)에서 본인이 볼 수 있는 화면만 읽었다.
원본 캡처는 `.private/site/`에만 있다. 이 문서의 ID, 이름, 토큰은 모두 자리표시자다.

## 1. 요약

- 사이버캠퍼스는 **Moodle 2.9**(2015년 버전) 기반에 UBION 자체 모듈과 자체 UI(`lxp-*`, `csms-*`)를 얹은 시스템이다. 근거는 AJAX 오류의 도움말 링크(`docs.moodle.org/29/...`)다.
- 최신 Moodle 웹서비스 함수가 없고, 학생 계정에는 "보안 키(토큰)" 메뉴가 없다. **주된 수집 경로는 로그인 세션 + 서버가 그린 HTML 파싱**이다.
- 마감 일정은 **iCal 내보내기 URL**로 HTML 없이 가져올 수 있다. 다만 이 URL은 개인 토큰이 들어간 비밀정보다.
- 전체 강좌 공지를 모아 보는 페이지(`mod/ubboard/my.php`)가 있다. "새 공지" 기능은 이 페이지 하나로 만들 수 있다.
- **학교 공지 「외부 AI 학습 서비스(GPAI 등) 학교 계정 입력 금지 안내」(2026-11-06)를 확인했다.** §7에 정리했다.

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
| 강의자료 | `/mod/ubfile/view.php?id={cmid}` → `/mod/ubfile/viewer.php?id={cmid}` | 페이지에는 "열기"(뷰어) 링크만 있다. 원본 파일 다운로드 경로는 확인하지 못했다 |
| VOD | `/mod/vod/view.php?id={cmid}` | 학습 기간, 출석 인정 기한 |
| 퀴즈 | `/mod/quiz/view.php?id={cmid}` | |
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

- 표준 Moodle 표(`.submissionstatustable`)가 아니라 UBION UI다: `.lxp-box > .lxp-info-box > .lxp-info > .lxp-info-items`. 각 항목은 `<div>라벨</div><div>값</div>` 쌍이다.
- 항목: 시도 수, **제출 여부**(`csms-chips-status-dot-complete` 등 상태 칩), 채점 상황, **종료 일시**, 마감까지 남은 기한, 최종 수정 일시, 첨부파일, 제출물 설명, 댓글
- 과제 설명은 `#intro`에 있다. 설명 본문에 마감일이 따로 적혀 있는 경우도 있다.
- 제출물 파일명에 학번과 이름이 들어가는 경우가 많다. **픽스처를 만들 때 반드시 익명화해야 한다.**

## 6. API 경로 검증

| 경로 | 결과 | 의미 |
|---|---|---|
| 페이지 로드 중 네트워크 | 문서 요청과 Google Analytics만 있고 AJAX 호출은 없다 | 화면은 모두 서버에서 HTML로 그린다 |
| `/lib/ajax/service.php` + 세션 sesskey로 `core_course_get_enrolled_courses_by_timeline_classification` 호출 | `invalidrecord` (external_functions에 없음), 도움말 링크 `docs.moodle.org/29` | Moodle 2.9라서 3.x 이후 함수가 없다 |
| `/user/preferences.php` | "보안 키" 메뉴가 없다 | 학생은 웹서비스 토큰을 직접 관리할 수 없다 |
| `/webservice/rest/server.php` | 엔드포인트는 존재한다 (2026-12-14 사전 조사) | 공식 코스모스 앱용으로 보인다. 앱 토큰 발급 경로는 시험하지 않았다 |

→ **결론:** 1차 구현은 "세션 쿠키 + HTML 파싱"으로 한다. 마감 일정은 iCal로 보완한다. 모바일 앱 토큰 경로는 mcp4lms 차단 사례와 §7 공지를 고려해 쓰지 않는다.

## 7. 학교 공지: 외부 AI 학습 서비스 학교 계정 입력 금지

- 게시: 사이버캠퍼스 전체 공지, 원격교육운영지원센터, 2026-11-06 (조회수 약 5,000)
- 요지: 일부 외부 AI 학습 서비스(GPAI 등)가 학교 계정(ID/PW)을 입력받아 **자동 로그인한 뒤 강의자료, 게시판 첨부파일, VOD 등을 무단으로 수집**했다. 이 서비스들은 **학교와 협의 없이** 운영되며, 비밀번호가 외부 업체 서버에 저장되어 포털·학사 계정까지 노출될 수 있다. 외부 서비스에 계정을 입력해 생기는 계정 도용, 개인정보 유출, **강의자료 반출** 피해는 학교가 보호하지 않는다.
- 이 프로젝트와의 관계:
  - 해당하지 않음: 비밀번호를 받지 않고, 외부 서버에 저장하지 않으며, 로컬에서만 실행한다.
  - 겹침: 자동 조회라는 기능, 학교와 협의하지 않았다는 상태.
  - 회색지대: 강의자료 본문이 LLM 제공자에게 전달된다.
- 판단: 본인용 사용은 위험이 낮다. **오픈소스로 공개하기 전에 학교(원격교육운영지원센터, 교수학습개발센터)와 협의**하는 것을 필수 조건으로 한다.

## 8. 설계에 대한 시사점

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
5. **제외:** VOD 다운로드와 STT, 첨부파일 일괄 다운로드, 참여자 목록

## 9. 남은 확인 사항

- [ ] `ubfile` 뷰어(`viewer.php`)에서 원본 파일이나 텍스트를 얻는 경로. 공지에 따르면 파일 뷰어에 오류가 있었다(2026-10-27)
- [ ] VOD 학습 진도와 출석 현황 페이지 위치
- [ ] 퀴즈 응시 여부와 점수 표시 구조
- [ ] 세션 쿠키 수명과 만료 시 리다이렉트 동작
- [ ] iCal 피드의 범위(`preset_time` 옵션)와 포함되는 이벤트 유형
