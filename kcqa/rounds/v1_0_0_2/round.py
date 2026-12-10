"""예시 차수 v1.0.0 2차(가상 데이터): 이름, 기준 수정일, 대상 벤더 안내, 옵션 티켓."""
from ..base import Ticket

NAME = "v1.0.0 2차"
FILE_TAG = "v1.0.0_2차"  # 시트 파일명에 쓰는 표시
REVISED = "2026-12-09"  # 판정 행(rows.py)을 마지막으로 고친 날
VENDOR_NOTE = "VA 7 · VB 2 · VC 3"

TOC = "목차 데이터 적재"

# 화면·시트 탭은 범위 가나다 순 > 티켓 오름차 순으로 정렬됩니다(base.ticket_sort_key).
# 이 목록의 순서는 다중 티켓 행 배정 우선순위입니다: 행 티켓 중 여기서 앞선 티켓으로 묶이므로,
# 잔존 확인·결함 아님 티켓(EX-203~206)은 함께 적힌 주 티켓보다 뒤에 둡니다.
# 범위·확인 내용은 docs/rounds/v1_0_0_2.md '검증 옵션' 표와 맞춥니다.
TICKETS = [
    Ticket("EX-201", "VB", "조항 제목이 머리말(headers)이 아닌 헤딩 + toc 행으로 잡히는지", TOC),
    Ticket("EX-207", "VC", "같은 단계 조항이 같은 level인지", TOC),
    Ticket("EX-209", "VB", "속표지·목차 쪽 줄로 만든 가짜 toc 행이 없는지", TOC),
    Ticket("EX-211", "VA", "level 규칙, 표지 Part·Chapter 한 청크", TOC),
    Ticket("EX-210", "전체", "제목 없는 점 번호 조항이 헤딩 + toc 행인지", TOC),
    Ticket("EX-202", "전체", "목차 마지막 줄이 표 안에 들어가는지", TOC),
    Ticket("EX-203", "VB", "(잔존 확인) 목차 첫 행이 목차 표가 아닌 headers로 빠지는지", TOC),
    Ticket("EX-204", "VB", "(결함 아님) 발췌본이라 toc 행 level이 원본과 다른 경우", TOC),
    Ticket("EX-208", "VC", "머리말 띠(Part·Chapter·Section)를 headers로 인식하는지", "머릿말 헤딩 처리"),
    Ticket("EX-205", "VC", "(잔존 확인) 표 제목 일부가 text로 중복되는지 (수동)", "목차 청크 중복 출력"),
    Ticket("EX-206", "VC", "(잔존 확인) 목차·머리말 줄이 text로 남는지", "목차 청크 분리"),
]

# 티켓이 여럿인 행에서 확인 종류로 티켓을 나누는 규칙
BY_CHECK = {
    "va_levels": "EX-211",
    "cover_same_chunk": "EX-211",
    "no_level7": "EX-211",
    "untitled_dotted": "EX-210",
    "list_numbers_unchanged": "EX-210",
}
