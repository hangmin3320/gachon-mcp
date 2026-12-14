"""사용자에게 보여 줄 수 있는 예외 계층 (계약 파일).

모든 예외는 `user_message`(한국어 한 문장)를 가진다. 메시지에 쿠키, 토큰, 전체 URL을 넣지 않는다.
"""

from __future__ import annotations


class GachonError(Exception):
    """이 프로젝트의 모든 사용자용 오류의 기반 클래스."""

    default_message = "사이버캠퍼스 요청 중 오류가 발생했습니다."

    def __init__(self, user_message: str | None = None) -> None:
        self.user_message: str = user_message or self.default_message
        super().__init__(self.user_message)


class NotLoggedInError(GachonError):
    default_message = "로그인이 필요합니다. login 도구를 실행하세요."


class SessionExpiredError(GachonError):
    default_message = "로그인 세션이 만료되었습니다. login 도구를 다시 실행하세요."


class BlockedPathError(GachonError):
    """정책상 접근하지 않는 경로(로그아웃, 채점, 참여자, 메시지, 관리자 등)."""

    default_message = "이 경로는 정책상 접근하지 않습니다."


class DownloadNotAllowedError(GachonError):
    default_message = "이 자료는 학교 뷰어에서 다운로드가 허용되지 않았습니다."


class ParseError(GachonError):
    """페이지 구조가 예상과 다르다(사이트가 바뀌었을 수 있다)."""

    default_message = "페이지 구조가 예상과 다릅니다. 사이버캠퍼스 화면이 바뀌었을 수 있습니다."
