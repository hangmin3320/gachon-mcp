# Changelog

이 프로젝트의 주요 변경 사항을 기록합니다.

형식은 [Keep a Changelog](https://keepachangelog.com/ko/1.1.0/)를 따르고, 버전은 [Semantic Versioning](https://semver.org/lang/ko/)을 따릅니다. 1.0.0 전까지는 `0.y.z`를 씁니다.

## [Unreleased]

## [0.1.0] - 2026-12-22

첫 릴리스입니다. 저장소는 학교와 협의할 때까지 private으로 유지합니다.

### Added

- Python 프로젝트 뼈대와 공용 계약: 읽기 전용 HTTP 클라이언트(GET 전용, 호스트·차단 경로 검사, 요청 간격 제한, 세션 만료 감지), stdio MCP 서버, 오류 계층, 개인정보 마스킹 (#6)
- `server_info` 도구: 서버 버전, 읽기 전용 안내, 로그인 세션 저장 여부 (#6)
- 브라우저 로그인: Playwright로 Chrome·Edge·Chromium 창을 열어 사용자가 직접 SSO 로그인하고, 세션과 iCal 내보내기 URL을 OS 키체인에 저장. `login`, `auth_status` 도구 (#9)
- CLI: `gachon-mcp [serve] | login | logout | status | cache clear` (#6, #9, #14)
- 강좌: `list_courses`(수강 강좌 목록), `get_course_outline`(주차별 구성, 텍스트 공지, 활동) (#8, #11)
- 공지: `list_notices`(전체·강좌별 ubboard 공지 목록, 제목·본문 검색), `get_notice`(본문과 첨부 목록) (#7)
- 마감과 과제: `list_deadlines`(iCal과 예정된 일정 합치기), `list_todo`(미제출 과제), `get_assignment`(제출·채점 상태, 피드백), `list_quizzes` (#12)
- 강의자료: `get_material_text`(학교가 허용한 다운로드 경로로 한 건씩 받아 PDF·PPTX·DOCX·TXT·MD를 텍스트로 변환, 7일 로컬 캐시), `list_folder` (#14)
- 진도와 성적: `get_progress`(주차별 VOD 출석 인정 현황, 출석·지각·결석 표시), `get_grades`(본인 성적 항목과 피드백) (#13, #18)
- 진도 페이지의 새 형식(`user_progress_a`, 출석·학습활동 칸) 지원 (#16, #18)
- 익명화한 사이버캠퍼스 페이지 픽스처와 파서·도구 테스트 (#5, #16)
- 실사이트 스모크 테스트 스크립트(사용자 본인 세션으로만 실행) (#17)
- README(클라이언트별 설치 안내, 데이터 흐름 고지)와 CHANGELOG

### Changed

- **호환성 깨짐:** `get_assignment`의 `files`(제출 파일명)를 없애고 `file_count`, `file_types`로 바꿈 (리뷰 M4, #27)
- `get_course_outline`의 게시판 활동에 `board_kind`(notice/qna/general) 추가 (#27)
- 런타임 의존성에 메이저 버전 상한 추가 (리뷰 L8, #26)
- 마감 목록에서 cmid가 달라도 제목과 마감 시각이 같으면 같은 일정으로 합침 (#12)

### Fixed

- 학기 섹션의 연도를 한 번만 추정하고, 강좌가 없는 홈에서 빈 목록을 반환 (#11)
- 요청 URL(iCal 토큰 포함)이 로그에 남지 않도록 httpx 로거를 WARNING으로 고정 (#15)
- 로그인 결과에 따라 CLI 메시지와 종료 코드를 나눔 (#9)

### Security

- 조교·교수 권한 강좌의 채점자 화면에서 다른 학생의 성적·진도를 읽지 않음. 과제는 요약 수치만 돌려줌 (#12, #13)
- 조교 권한 강좌의 진도 보고서를 권한 안내 문구와 함께 거부 (#19)
- URL 인코딩된 실명이 남은 픽스처 익명화 보완 (#10)
- 강의자료 다운로드 전에 학교 뷰어의 다운로드 허용 여부를 상태 조회 POST 한 건으로 확인 (리뷰 M1, ADR 0003, #28)
- 사이트 경로 검사를 허용 목록 방식으로 바꾸고, PATH_INFO, action 변형, 다른 사용자 쿼리 키, 443 외 포트를 거부 (리뷰 M2, L1, L5, #28)
- pluginfile 다운로드의 리다이렉트 대상에도 허용 규칙 적용 (리뷰 L2, #28)
- HTML·iCal 응답에 5MB 크기 상한과 60초 전체 시간 상한 (리뷰 L3, #28)
- `get_notice`가 과목공지 게시판 글만 열고, 질의응답·일반 게시판 글은 거부 (리뷰 M3, #27)
- 출력 안전망이 학번·이메일을 가리고 휴대폰 형식(`010.1234.5678`, `+82`)을 더 잡음 (리뷰 M5, L6, #27)
- 채점자 이름이 일반 텍스트여도 과제 피드백에서 뺌 (리뷰 I2, #27)
- 강의자료 캐시에 원본 파일을 저장하지 않고, 만료 캐시를 하루 한 번 자동 삭제하며, `logout`이 캐시도 지움 (리뷰 L4, #26)
- DOCX·PPTX의 압축 해제 크기(200MB)와 항목 수(10,000)를 파싱 전에 검사해 압축 폭탄 거부 (리뷰 L7, #26)
- 보안·개인정보 독립 리뷰 기록 `docs/reviews/2026-12-22-security-privacy.md` (#23)

[Unreleased]: https://github.com/hangmin3320/gachon-mcp/compare/v0.1.0...develop
[0.1.0]: https://github.com/hangmin3320/gachon-mcp/releases/tag/v0.1.0
