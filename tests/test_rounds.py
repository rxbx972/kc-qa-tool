import copy
import json
from collections import Counter
from pathlib import Path

import pytest

from kcqa.analyzer import analyze_rows, base_kind
from kcqa.checks import CHECKS
from kcqa.rounds import load_rounds
from kcqa.rounds.v1_0_0_2 import DOCS, ROWS, match_doc, rows_for

from .conftest import BASE

DATA = Path(__file__).parent / "data"
SNAP = json.loads((DATA / "v1_0_0_snapshot.json").read_text(encoding="utf-8"))
_EMPTY = copy.deepcopy(BASE)
_EMPTY["metadata"]["toc_entries"] = []
FIXTURES = {"BASE": BASE, "empty_toc": _EMPTY}


def test_docs_count():
    assert len(DOCS) == 12


def test_match_va():
    assert match_doc("VA-RULES_Pt3_Ch10_sample.pdf").key == "VA_Pt3_Ch10"
    assert match_doc("VA-RULES_Pt6_Ch2_sample.pdf").key == "VA_Pt6_Ch2"


def test_match_bv_abs():
    assert match_doc("VB-RULES_PartF_2025-07_sample.pdf").key == "VB_PartF"
    assert match_doc("VC-RULES_part-5c1-jul25_sample.pdf").key == "VC_part-5c1"
    assert match_doc("VC-RULES_part-4-jul25_x.pdf").key == "VC_part-4"


def test_match_unknown():
    assert match_doc("random.pdf") is None
    assert match_doc("VA-RULES_Pt3_Ch1_x.pdf") is None  # Ch10과 혼동 금지


def test_rows_counts():
    c = Counter(DOCS[r.doc_key].vendor for r in ROWS)
    assert c == {"VA": 21, "VB": 8, "VC": 12}


def test_every_doc_has_rows():
    assert all(rows_for(k) for k in DOCS)


def test_every_row_has_check():
    for r in ROWS:
        assert base_kind(r.kind), r
        assert r.checks, r
        for name, params in r.checks:
            assert name in CHECKS, (r, name)


def test_rows_identical_to_snapshot():
    cur = [{"doc_key": r.doc_key, "pages": r.pages, "tickets": r.tickets, "kind": r.kind,
            "expected": r.expected, "checks": [[n, p] for n, p in r.checks]} for r in ROWS]
    assert json.loads(json.dumps(cur, ensure_ascii=False)) == SNAP["rows"]


@pytest.mark.parametrize("name", ["BASE", "empty_toc"])
def test_all_tickets_verdicts_unchanged(name):  # 회귀: 전체 티켓 = 기존 판정
    refined = copy.deepcopy(FIXTURES[name])
    got = [[r.row.doc_key, r.row.pages, r.verdict, r.actual] for r in analyze_rows(ROWS, refined)]
    assert got == SNAP["verdicts"][name]


def test_load_rounds():
    rounds = load_rounds()
    assert "v1_0_0_2" in rounds and rounds["v1_0_0_2"].name == "v1.0.0 2차"
    r2 = rounds["v1_0_0_2"]
    # 범위 가나다 순 > 티켓 오름차 순
    assert r2.ticket_ids() == ["EX-208", "EX-201", "EX-202", "EX-203", "EX-204", "EX-207",
                               "EX-209", "EX-210", "EX-211", "EX-206", "EX-205"]
    assert [t.scope for t in r2.tickets] == ["머릿말 헤딩 처리"] + ["목차 데이터 적재"] * 8 + ["목차 청크 분리", "목차 청크 중복 출력"]
    assert rounds["v1_0_0_1"].ticket_ids() == ["데이터 누락", "LaTeX"]
    assert r2.tickets[1].label == "EX-201"


def test_check_tickets_split_va_common():
    row = next(r for r in ROWS if r.doc_key == "VA_Pt4_Ch2" and r.pages == "전체")
    assert row.check_tickets == ["EX-211", "EX-210"]


def test_check_tickets_first_option_ticket():
    row = next(r for r in ROWS if r.doc_key == "VB_PartF" and r.pages == "2~3")  # "EX-209, EX-204"
    assert set(row.check_tickets) == {"EX-209"}
    row = next(r for r in ROWS if r.doc_key == "VB_PartF" and r.pages == "2")  # "EX-204, EX-209"
    assert set(row.check_tickets) == {"EX-209"}


def test_no_rows_left_in_other():  # 기타(EX-205·EX-206·EX-203·EX-204)를 티켓별로 나눔
    assert not [r for r in ROWS if "기타" in r.check_tickets]
    by = {t: sum(1 for r in ROWS if set(r.check_tickets) == {t}) for t in ("EX-205", "EX-206", "EX-203", "EX-204")}
    assert by == {"EX-205": 1, "EX-206": 2, "EX-203": 1, "EX-204": 1}


def test_mixed_rows_stay_with_main_ticket():  # "EX-204, EX-209"처럼 뒤 티켓이 앞에 적혀도 주 티켓으로
    row = next(r for r in ROWS if r.doc_key == "VB_PartF" and r.tickets == "EX-204, EX-209")
    assert set(row.check_tickets) == {"EX-209"}
    assert all(len(r.check_tickets) == len(r.checks) for r in ROWS)


def test_row_keys_unique():
    assert len({r.key for r in ROWS}) == len(ROWS)


def test_match_requires_edition():
    assert match_doc("VB-RULES_PartB_2026-01_x.pdf") is None
    assert match_doc("VC-RULES_part-4-jan26_x.pdf") is None


def test_tickets_for_doc():
    rnd = load_rounds()["v1_0_0_2"]
    assert rnd.tickets_for_doc("VC_part-4") == ["EX-208", "EX-207"]


def test_round_sort_newest_first():
    from kcqa.rounds import round_sort_key
    names = ["v1_0_0_2", "v2_0_10_1", "v1_0_0_1", "v2_0_5_1"]
    assert sorted(names, key=round_sort_key, reverse=True) == ["v2_0_10_1", "v2_0_5_1", "v1_0_0_2", "v1_0_0_1"]


def test_round1_rows():
    from kcqa.rounds.v1_0_0_1 import ROUND as R1
    assert len(R1.docs) == 12 and len(R1.rows) == 24
    assert R1.ticket_ids() == ["데이터 누락", "LaTeX"]
    assert [(t.scope, t.label) for t in R1.tickets] == [("데이터 누락", "티켓 없음"), ("LaTeX", "EX-101, EX-102")]
    assert all(R1.tickets_for_doc(k) == ["데이터 누락", "LaTeX"] for k in R1.docs)
    assert R1.match_doc("VA-RULES_Pt3_Ch10_sample.pdf").key == "VA_Pt3_Ch10"
    assert {n for r in R1.rows for n, _ in r.checks} == {"pdf_missing", "latex_misread"}
