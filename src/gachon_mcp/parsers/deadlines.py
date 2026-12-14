"""마감 파서 (담당: deadlines 워커).

담당 페이지:
- iCal 내보내기 (`/calendar/export_execute.php`, `http.fetch_ical`로 받음)
- `/calendar/view.php?view=upcoming` 예정된 일정
- `/mod/assign/view.php?id={cmid}` 과제(설명, 제출 여부, 남은 기한)
- `/mod/quiz/index.php?id={courseId}`, `/mod/quiz/view.php?id={cmid}` 퀴즈
"""
