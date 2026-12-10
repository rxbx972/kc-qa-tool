"""v1.0.0 1차: 원본 PDF 대비 page_content 누락·LaTeX 오인식 (예시 차수, 가상 데이터)."""
from ..base import Ticket

NAME = "v1.0.0 1차"
FILE_TAG = "v1.0.0_1차"
REVISED = "2026-12-10"
VENDOR_NOTE = "VA 7 · VB 2 · VC 3"

MISSING = "데이터 누락"
LATEX = "LaTeX"

# 범위·확인 내용은 docs/rounds/v1_0_0_1.md '검증 옵션' 표와 맞춥니다.
TICKETS = [
    Ticket(MISSING, "전체", "원본 쪽 텍스트 ↔ 그 쪽 청크들의 page_content + page_meta.headers·footers",
           MISSING, "티켓 없음"),
    Ticket(LATEX, "전체", "page_content의 수식 ↔ 그 청크 쪽의 원본 텍스트", LATEX, "EX-101, EX-102"),
]

BY_CHECK = {"pdf_missing": MISSING, "latex_misread": LATEX}
