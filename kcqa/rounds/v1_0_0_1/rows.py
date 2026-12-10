"""v1.0.0 1차 판정 행: 문서마다 '데이터 누락'·'LaTeX' 한 행씩.

원본 PDF 쪽별 텍스트(업로드 때 실행 폴더에 저장한 source_pages.json)와 refined.json documents.page_content를 비교한다.
- 데이터 누락: 원본의 연속 8단어 이상이 통째로 없으면 Fail, 3~7단어면 검토 필요, 그보다 짧은 차이는 잡음으로 무시.
  page_meta의 headers·footers로 옮겨진 글자는 누락이 아니다.
- LaTeX: 일반 낱말이 수식으로 바뀐 것, 원본에 없는 수식 글자를 후보로 보여 주고 검토 필요(사람이 확정).
"""
from __future__ import annotations

from typing import List

from ..base import Row
from .docs import DOCS
from .round import LATEX, MISSING

MISSING_TXT = "원본 PDF의 글자가 page_content(또는 headers·footers)에 빠짐없이 있음"
LATEX_TXT = "page_content의 LaTeX 수식이 원본 PDF 글자와 맞음 — 일반 글자·번호가 수식으로 바뀌지 않음"

ROWS: List[Row] = []
for _key in DOCS:
    ROWS.append(Row(_key, "전체", MISSING, "검증", MISSING_TXT, [("pdf_missing", {})]))
    ROWS.append(Row(_key, "전체", LATEX, "검증", LATEX_TXT, [("latex_misread", {})]))
