# 0003. 강의자료 다운로드 허용 여부를 학교 뷰어와 같은 상태 조회 POST로 확인한다

- 상태: Accepted
- 날짜: 2026-12-22
- 근거: `docs/reviews/2026-12-22-security-privacy.md` M1, `docs/decisions/0001-lecture-material-content.md`

## 배경

- ADR 0001은 "학교 뷰어가 다운로드를 허용한 파일만 `download.php`로 받는다"고 정했다. 그런데 구현은 뷰어를 보지 않고 `download.php`를 바로 불렀고, 서버가 HTML을 주거나 외부로 리다이렉트할 때만 "허용 안 됨"으로 판단했다(리뷰 M1). `download.php`가 권한을 따로 검사하지 않으면 교수가 다운로드를 끈 자료도 받게 된다.
- 학교 뷰어는 자료를 열 때 `POST /local/ubdoc/worker.php`에 `job=checkState&id={cmid}&tp=m&pg=ubfile&item=&fid=`를 보내 상태를 묻는다. 응답 JSON의 `file_download`가 `1`일 때만 다운로드 버튼을 보여 주고, 값이 없으면 0으로 본다. `state_code`는 100이 변환 완료다.
- 같은 요청을 GET으로 보내면 `Wrong Access`가 온다. GET만으로는 이 신호를 얻을 수 없다.
- 지금까지 원칙 2(읽기 전용)는 구현상 "사이트에는 GET만 보낸다"로 지켜 왔다.

## 결정

1. **원칙 2에 예외 하나를 둔다.** 학교 뷰어가 하는 것과 같은 다운로드 허용 상태 조회 POST 한 건만 보낸다. 다른 POST는 계속 보내지 않는다.
2. **전용 메서드로만 보낸다.** `CyberCampusClient.ubfile_download_allowed(cmid)`가 경로, `job` 값, 필드 이름을 코드에 고정해서 보낸다. 임의 URL이나 임의 본문으로 POST하는 일반 메서드는 만들지 않는다. `worker.php`는 GET 허용 목록에 넣지 않는다.
3. **GET과 같은 보호를 적용한다.** 속도 제한, 세션 쿠키, 호스트·포트 검사, 세션 만료 감지(로그인 페이지로 303)를 그대로 거친다. 리다이렉트는 따라가지 않는다.
4. **두 필드만 읽는다.** `state_code == "100"`이고 `file_download == "1"`일 때만 허용으로 본다. JSON이 아니거나, 필드가 없거나, 값이 다르면 허용하지 않는다. `file_url`, `file_id`, `owner_id` 같은 다른 필드는 읽거나 저장하거나 반환하지 않는다. 뷰어 변환 서버로 직접 가는 우회 경로가 되기 때문이다.
5. `materials.fetch.download_ubfile`은 `download.php`를 부르기 전에 이 확인을 하고, 허용되지 않으면 `download.php`를 부르지 않는다.

## 결과

- 좋은 점: ADR 0001의 "허용된 파일만" 약속을 서버 응답을 보고 추측하지 않고 학교가 쓰는 신호로 지킨다. 이 요청은 상태를 바꾸지 않는 조회이고, 사용자가 브라우저에서 자료를 열 때 뷰어가 보내는 요청과 같다.
- 감수할 점:
  - 강의자료 한 건을 받을 때 요청이 하나 늘어난다.
  - 공개 문서가 없는 뷰어 내부 API에 기대므로, 유비온이 이 API를 바꾸면 모든 ubfile이 "다운로드가 허용되지 않은 자료"로 보인다. 이때 실패는 받지 않는 쪽이라 안전하다. 그렇게 되면 hotfix로 따라간다.
  - "사이트에는 GET만 보낸다"는 단순한 규칙이 "GET만, 단 이 POST 한 건은 예외"로 바뀐다. 테스트(`test_no_write_methods`, `test_worker_not_reachable_by_get`)로 예외가 넓어지지 않게 고정한다.
