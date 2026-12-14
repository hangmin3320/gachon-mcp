# 테스트 픽스처

2026-12-14에 학생 본인 계정으로 사이버캠퍼스 화면을 캡처해 익명화한 파일이다. 파서 테스트는 이 파일만 쓴다. **실사이트에 요청하지 않는다.**

## 만드는 방법

1. 오케스트레이터가 로그인된 브라우저에서 각 페이지의 `#region-main`만 잘라 `.private/site/raw/`에 받는다(gitignore 대상).
   - 받을 때 `<script>`, `<style>`, SVG 내용을 지운다.
   - 자유 서술 본문(공지 본문, 내 제출물 본문, 피드백)은 "본문 예시 텍스트입니다…"로 바꾼다.
   - 진도 페이지의 개인정보 표는 가짜 값으로 바꾼다.
2. `scripts/anonymize_fixture.py`를 실행한다. 실명, 학번, user id, 교수·작성자·채점자 이름(`인물A`…), 학수번호(`90001_001`…), 이메일, 전화번호, IP, sesskey, 토큰을 치환한다.

공통 형태:
- 각 HTML은 `<html lang="ko|en"><body class="…원래 body 클래스…">` 안에 `<div id="region-main">…</div>` 하나다.
- body 클래스에는 강좌 형식(`format-ubsweeks`), 언어(`lang-ko`/`lang-en`) 같은 정보가 남아 있다.
- 헤더, 내비게이션, 블록(사이드바)은 없다. 로그인 여부 판정(로그아웃 링크)은 http 계층이 하므로 픽스처에는 필요 없다.

## 파일

| 파일 | 페이지 | 특징 |
|---|---|---|
| `dashboard/home.html` | `/` | `ul.my-course-lists li a.course_link` 10개. 교과 8개, 비교과 1개, 온라인 수료과정 1개. 학기 라벨이 있는 것과 없는 것, `span.new` 배지, 교수 여러 명(`/` 구분) |
| `course/ko_weeks.html` | `/course/view.php` (한국어) | ubsweeks 17섹션, 현재 주차 섹션 중복, `.summary` 텍스트 공지, ubboard·ubfile·assign |
| `course/en_weeks_folder.html` | 강좌 (영어 강좌) | folder·vod·assign·ubfile |
| `course/ko_labels.html` | 강좌 | `label` 18개(텍스트 공지), assign |
| `course/ko_mixed.html` | 강좌 | zoom·url·vod·quiz·assign·ubfile, 긴 설명문 |
| `notices/my.html` | `/mod/ubboard/my.php` | 전체 강좌 공지 목록(번호, `[과목] 제목`, 작성자, 작성일, 조회수), 페이지 링크, 검색 폼 |
| `notices/article_attachment.html` | `/mod/ubboard/article.php` | `.ubboard_view`, 첨부 PDF 1개 |
| `deadlines/assign_ko_submitted.html` | 과제 (한국어) | 제출 완료, 미채점, 첨부 |
| `deadlines/assign_ko_onlinetext_graded.html` | 과제 (한국어) | 온라인 텍스트 제출, 채점됨, 조기 제출, 피드백 |
| `deadlines/assign_en_graded_early.html` | 과제 (영어) | Submitted, Graded, earlysubmission, 파일 2개, 피드백 |
| `deadlines/assign_en_noattempt_overdue.html` | 과제 (영어) | **No attempt**, overdue, Graded |
| `deadlines/assign_en_group.html` | 과제 (영어) | 팀 과제(Group 항목), 제출, 채점 |
| `deadlines/assign_ko_grader_summary.html` | 과제 (한국어) | **채점자(조교) 화면**: 대상자 수, 제출한 대상자 수, 채점 필요 수. 학생 상태가 없다 |
| `deadlines/quiz_index_en.html` | `/mod/quiz/index.php` | Week, Name, Quiz closes, Grade |
| `deadlines/quiz_view_en.html` | `/mod/quiz/view.php` | 마감된 퀴즈, 응시 기록 없음 |
| `deadlines/vod_index_en.html` | `/mod/vod/index.php` | Week, Name, Description |
| `deadlines/calendar_upcoming.html` | `/calendar/view.php?view=upcoming` | 예정된 일정 5건(과제, VOD) |
| `deadlines/calendar_monthnow.ics` | iCal 내보내기(`preset_time=monthnow`) | VEVENT 7개. DESCRIPTION은 예시 문장으로 바뀜 |
| `progress/progress_en.html` | `/report/ubcompletion/progress.php` | **맨 위 개인정보 표(가짜 값)**, `user_progress` 주차별 표, `progress_detail` 표 2개 |
| `progress/progress_a_ko.html` | `progress.php` → 303 → `/report/ubcompletion/user_progress_a.php` (강좌에 따라 이 화면으로 감) | **다른 형식**: `table.user_progress_table`, 열 = 주차, 강의 자료, 출석인정 요구시간, 총 학습시간(`1회 열람` 포함), 학습활동(O/X), 출석(O/▲/X). 맨 위 개인정보 표(라벨 `학번`, `이름`, `휴대 전화`, 가짜 값), `progress_detail` 표 |
| `progress/grades_en.html` | `/grade/report/user/index.php` | `user-grade` 표 |
| `materials/folder.html` | `/mod/folder/view.php` | `.foldertree`, `pluginfile …/mod_folder/content/0/<파일>?forcedownload=1` 3개 |
| `materials/ubfile_view.html` | `/mod/ubfile/view.php` | "열기" 링크(`/mod/ubfile/viewer.php?id=`)만 있음. 원본 다운로드는 `/local/ubdoc/download.php?id=<cmid>&tp=m&pg=ubfile` |

## 없는 것 (필요하면 오케스트레이터에게 요청)

- 다운로드가 꺼진 ubfile, 지각 제출(`latesubmission`), 응시 기록이 있는 퀴즈
- 강의자료 원본 파일(PDF, PPTX, DOCX). B5는 테스트용 더미 파일을 직접 만든다.
- 로그인 페이지, 세션 만료 응답. A1의 http 테스트가 respx로 직접 만든다.
