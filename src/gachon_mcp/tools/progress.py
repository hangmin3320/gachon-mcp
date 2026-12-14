"""학습 진도·성적 도구 (담당: progress 워커)."""

from __future__ import annotations

from mcp.server.mcpserver import MCPServer

from gachon_mcp.parsers.progress import Grades, Progress, parse_grades, parse_progress
from gachon_mcp.tools._common import client, gachon_tool


def register(mcp: MCPServer) -> None:
    @mcp.tool()
    @gachon_tool
    async def get_progress(course_id: int) -> Progress:
        """한 강좌의 주차별 VOD(녹화강의)·온라인 수업 출석 인정 현황을 본다.

        "출석 인정 시간 채웠어?", "몇 주차 영상을 덜 봤어?", "온라인 출석 현황", "결석한 주차 있어?"
        처럼 동영상 학습 진도나 출석·지각·결석 여부를 물을 때 쓴다.
        course_id는 list_courses로 얻는다.

        각 행은 주차의 학습자료 하나다. required(출석 인정 요구 시간)와
        recognized(인정된 학습 시간)를 'MM:SS' 또는 'HH:MM:SS' 문자열과 초 단위 값으로 준다.
        자료가 없는 주차는 resource가 null인 행으로 남는다.

        강좌에 따라 화면 형식이 달라, 일부 강좌는 학습활동·출석 칸이 더 있다.
        - attendance: 사이트의 출석 표시. O=출석(present), ▲=지각(late), X=결석(absent).
          이 칸이 없는 강좌는 null이다.
        - activity_done: 학습활동 표시. O면 true, X(또는 ▲)면 false, 칸이 없으면 null.
        - satisfied: attendance가 있으면 출석(O)일 때만 true(지각·결석은 false),
          없으면 인정 시간이 요구 시간 이상인지로 정한다.

        unsatisfied_weeks는 출석을 인정받지 못한(시간 미달·지각·결석) 자료가 있는 주차,
        late_weeks·absent_weeks는 출석 칸이 지각·결석인 주차다(출석 칸이 없는 강좌는 빈 목록).
        학번·이름·연락처와 시청 기록(시각, IP, 기기)은 담지 않는다.
        """
        async with client() as c:
            html = await c.get_html("/report/ubcompletion/progress.php", {"id": course_id})
        return parse_progress(html)

    @mcp.tool()
    @gachon_tool
    async def get_grades(course_id: int) -> Grades:
        """한 강좌에서 본인의 성적 항목(과제·시험 점수, 범위, 백분율, 피드백)을 본다.

        "중간고사 몇 점이야?", "이 과목 성적 나왔어?", "과제 피드백 확인"처럼 점수나
        채점 결과를 물을 때 쓴다. course_id는 list_courses로 얻는다.

        is_category가 true인 행은 성적 카테고리 제목이다. 아직 채점되지 않았거나 값이 없는
        칸은 null이다. 교수자가 성적을 숨긴 항목은 화면에 나오지 않으므로 여기에도 없다.
        """
        async with client() as c:
            html = await c.get_html("/grade/report/user/index.php", {"id": course_id})
        return parse_grades(html)
