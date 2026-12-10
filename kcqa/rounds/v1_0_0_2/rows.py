"""예시 차수 v1.0.0 2차 판정 행(가상 데이터).

Row.pages / tickets / kind / expected 는 QA 문서의 기대 결과 표 칸 문자열 — '실제 결과' 칸을 찾는 키.
kind의 번호(`결함 아님 5`)는 노운 이슈 표의 근거 번호.
확인별 티켓(check_tickets)은 round.py 규칙으로 차수 로딩 시 정해진다.
"""
from __future__ import annotations

from typing import List

from ..base import H, Row

LEVEL_RULE = "Part 1 > Chapter 2 > Section 3 > 조항 번호 단마다 +1"
COMMON_VA = [("va_levels", {}), ("untitled_dotted", {})]
COMMON_TXT = f"공통: {LEVEL_RULE} / 제목 없는 점 번호 조항 헤딩 + toc 행"
COVER_TXT = "표지 Part·Chapter 사이 본문이 없어 한 청크, 최상위(level 1 Part) 청크라 `hierarchy` null"
L7_TXT = "level 7 이상 헤딩 없음(6단을 넘는 조항은 본문)"
UD_TXT = "제목 없는 점 번호 조항 헤딩 + toc 행, 목록 번호·제목 있는 조항 변화 없음"


def cover(doc_key: str) -> Row:
    return Row(doc_key, "1", "EX-211", "재검증", COVER_TXT, [("cover_same_chunk", {})])


ROWS: List[Row] = [
    # ---------------------------------------------------------------- VA
    Row("VA_Pt3_Ch10", "1", "EX-211", "재검증",
        "`Part 3 Structure` level 1, `Chapter 10 Additional rules` level 2",
        [H(1, text="Part 3 Structure", level=1), H(1, text="Chapter 10 Additional rules", level=2)]),
    cover("VA_Pt3_Ch10"),
    Row("VA_Pt3_Ch10", "5", "EX-211, EX-204", "재검증",
        "Section 헤딩 level 3, `2 Bottom impact load` level 4, `2.1 Design bottom impact load` level 5",
        [H(5, text="Section", level=3), H(5, clause="2", level=4), H(5, clause="2.1", level=5)]),
    Row("VA_Pt3_Ch10", "전체", "EX-210", "재검증", UD_TXT,
        [("untitled_dotted", {}), ("list_numbers_unchanged", {})]),

    Row("VA_Pt4_Ch2", "3", "EX-202, EX-206", "재검증",
        "`1.1 Introduction…12`이 목차 표 마지막 행, 별도 text 청크 없음",
        [("in_table", {"page": 3, "text": "1.1 Introduction"})]),
    Row("VA_Pt4_Ch2", "전체", "EX-211, EX-210", "결함 아님 1", COMMON_TXT, COMMON_VA),
    cover("VA_Pt4_Ch2"),

    Row("VA_Pt4_Ch6", "전체", "EX-210", "재검증",
        "제목 없는 점 번호 조항이 모두 헤딩 + toc 행(title = 첫 문단 문장), 뒤 문단·a) b) 목록은 그 헤딩 본문",
        [("untitled_dotted", {}), ("list_numbers_unchanged", {})]),
    cover("VA_Pt4_Ch6"),
    Row("VA_Pt4_Ch6", "전체", "EX-211", "재검증", L7_TXT, [("no_level7", {})]),
    Row("VA_Pt4_Ch6", "4", "EX-202", "잔존 확인", "`4.2 Storage tanks…20` text로 남음",
        [("text_remains", {"page": 4, "text": "4.2 Storage tanks"})]),

    Row("VA_Pt4_Ch8", "6", "EX-202, EX-206", "재검증",
        "`Section 9 Example installations…64`이 표 마지막 행, `item_label: table`, `is_toc: true`",
        [("in_table", {"page": 6, "text": "Section 9 Example installations", "require_is_toc": True})]),
    Row("VA_Pt4_Ch8", "전체", "EX-211, EX-210", "결함 아님 1", COMMON_TXT, COMMON_VA),
    cover("VA_Pt4_Ch8"),

    Row("VA_Pt4_Ch9", "전체", "EX-211, EX-210", "재검증", COMMON_TXT, COMMON_VA),
    cover("VA_Pt4_Ch9"),

    Row("VA_Pt6_Ch2", "8", "EX-210", "결함 아님 1",
        "점 3개 조항(`3.1.2.4` 등, level 7)은 본문 유지",
        [("text_remains", {"page": 8, "text": "3.1.2.4 Example clause"}), ("no_level7", {})]),
    Row("VA_Pt6_Ch2", "전체", "EX-211", "재검증", LEVEL_RULE, [("va_levels", {})]),
    cover("VA_Pt6_Ch2"),

    Row("VA_Pt7_Ch2", "전체", "EX-211, EX-210", "재검증", COMMON_TXT, COMMON_VA),
    cover("VA_Pt7_Ch2"),

    # ---------------------------------------------------------------- VB
    Row("VB_PartB", "2~3", "EX-209", "재검증", "속표지 목록 줄로 만든 toc 행 없음, 글자는 본문 줄로 남음",
        [("no_fake_toc", {"page": [2, 3]})]),
    Row("VB_PartB", "12", "EX-202", "잔존 확인", "`1.1 General` 목차 줄이 text로 남음",
        [("text_remains", {"page": 12, "text": "1.1 General"})]),

    Row("VB_PartF", "2~3", "EX-209, EX-204", "재검증",
        "속표지 PART 줄로 만든 toc 행(제목 빈 행, URL 행) 없음",
        [("no_fake_toc", {"page": [2, 3], "patterns": ["example.com"]})]),
    Row("VB_PartF", "2", "EX-204, EX-209", "결함 아님 2",
        "문서 제목 행(`SAMPLE RULES FOR …`)은 level 2로 남음",
        [H(2, text="SAMPLE RULES FOR", level=2)]),
    Row("VB_PartF", "20, 22", "EX-201, EX-203", "재검증",
        "`2.4 Example procedures`(20), `3.1 Record keeping`(22)이 headers에서 빠지고 헤딩 + toc 행. `Pt F, Ch 2, Sec 1`은 headers 유지",
        [("not_in_headers", {"page": 20, "text": "2.4 Example procedures", "keep_prefix": "Pt F"}),
         ("not_in_headers", {"page": 22, "text": "3.1 Record keeping", "keep_prefix": "Pt F"})]),
    Row("VB_PartF", "5, 14", "EX-203", "잔존 확인",
        "목차 쪽 첫 행이 목차 표에 들어가지 않고 `headers`로 빠지는 현상 남음",
        [("header_remains", {"page": 5, "text": "3 Example section"}),
         ("header_remains", {"page": 14, "text": "88"})]),
    Row("VB_PartF", "30", "EX-204", "결함 아님 3",
        "발췌본이라 toc 행 level이 원본과 다름",
        [("manual", {"page": 30, "note": "toc 행 level 기록"})]),
    Row("VB_PartF", "9", "EX-202", "확인 필요",
        "`2.1 Pumps`: 번호 `2.1`만 표 마지막 행, `Pumps`는 text",
        [("in_table", {"page": 9, "text": "2.1"}), ("text_remains", {"page": 9, "text": "Pumps"})]),

    # ---------------------------------------------------------------- VC
    Row("VC_part-3", "11", "EX-202, EX-205", "재검증",
        "`TABLE 2 Example values…40`이 표 행에만 있고 수식 text 청크 없음",
        [("in_table", {"page": 11, "text": "TABLE 2 Example values", "last_row": False,
                       "absent_text": "X _{min}"})]),
    Row("VC_part-3", "15", "EX-202, EX-206", "재검증",
        "`8.1 General…52`이 표 마지막 행, `item_label: table`, `is_toc: true`",
        [("in_table", {"page": 15, "text": "8.1 General", "require_is_toc": True})]),
    Row("VC_part-3", "9", "EX-206", "잔존 확인", "`6.1 General…30` text로 남음",
        [("text_remains", {"page": 9, "text": "6.1 General"})]),
    Row("VC_part-3", "21", "EX-206", "잔존 확인", "`Example Panels…120` text로 남음",
        [("text_remains", {"page": 21, "text": "Example Panels 120"})]),

    Row("VC_part-4", "29", "EX-208", "재검증",
        "`page_meta.headers` = `Part 4 Systems and Equipment`, `Chapter 6 Pipe Systems`, `Section 2 Metal Pipes`, `4-6-2`. 본문 첫 문단 유지, toc에 머리말 행 없음",
        [("in_headers", {"page": 29,
                         "lines": ["Part 4 Systems and Equipment", "Chapter 6 Pipe Systems",
                                   "Section 2 Metal Pipes", "4-6-2"],
                         "no_heading": "Part 4 Chapter 6", "body_starts": "the unit has been tested"})]),
    Row("VC_part-4", "29", "EX-207", "재검증", "`5.13`과 `7.1`이 같은 level",
        [("same_level", {"page": 29, "clauses": ["5.13", "7.1"]})]),
    Row("VC_part-4", "30", "EX-208", "재검증", "이미 정상이던 머리말·본문 첫 문단 변화 없음",
        [("has_headers", {"page": 30})]),
    Row("VC_part-4", "29", "EX-208", "결함 아님 1",
        "toc chapter가 앞 쪽 헤딩 값을 이어받아 머리말과 다를 수 있음",
        [("manual", {"page": 29, "note": "toc chapter 값 기록"})]),

    Row("VC_part-5c1", "12~13", "EX-207", "재검증",
        "`8.1.1`·`8.1.2`가 헤딩 + toc 행, `8`·`8.1`·`8.1.x` level = 3·4·5",
        [H(12, clause="8.1.1", level=5), H(13, clause="8.1.2", level=5),
         H([12, 13], clause="8", level=3), H([12, 13], clause="8.1", level=4)]),
    Row("VC_part-5c1", "7", "EX-205", "잔존 확인", "표 제목의 첨자가 text로 중복되는지",
        [("manual", {"page": 7, "note": "첨자 text 중복 여부 확인"})]),
    Row("VC_part-5c1", "10", "EX-202", "잔존 확인", "`4.3 Example renewal…44` 표에도 text에도 없음",
        [("text_absent", {"page": 10, "text": "4.3 Example renewal"})]),
    Row("VC_part-5c1", "본문", "EX-210", "재검증", "`1.`·`a)`·`(i)` 목록 번호와 제목 있는 조항 변화 없음",
        [("list_numbers_unchanged", {})]),
]
