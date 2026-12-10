from kcqa.options import plan_option
from kcqa.rounds.v1_0_0_2 import ROUND as RND

VC4 = "VC-RULES_part-4-jul25_sample.pdf"
VA = "VA-RULES_Pt3_Ch10_sample.pdf"
BVB = "VB-RULES_PartB_2025-07_sample.pdf"


def test_non_golden_blocks():
    p = plan_option(RND, [VC4, "random.pdf"], ["EX-207"])
    assert p.errors == ["골든셋이 아닌 파일: random.pdf → 옵션을 끄거나 파일을 빼세요"]


def test_applicable_for_abs4():
    assert plan_option(RND, [VC4], ["EX-207"]).applicable == ["EX-208", "EX-207"]


def test_inapplicable_ticket_rejected():
    p = plan_option(RND, [VC4], ["EX-207", "EX-201"])
    assert p.errors == ["올린 파일에 해당 문서 없는 티켓: EX-201"]


def test_unknown_ticket_rejected():
    assert plan_option(RND, [VC4], ["EX-999"]).errors == ["올린 파일에 해당 문서 없는 티켓: EX-999"]


def test_zero_tickets():
    assert plan_option(RND, [VC4], []).errors == ["선택한 티켓이 없습니다. 옵션을 끄면 산출물만 받습니다"]


def test_duplicate_golden_doc_allowed():
    p = plan_option(RND, [VC4, VC4], ["EX-207"])
    assert not p.errors and [d["doc_key"] for d in p.docs] == ["VC_part-4", "VC_part-4"]


def test_notes_for_docs_without_rows():
    p = plan_option(RND, [VC4, VA], ["EX-207"])
    assert p.notes == ["VA 파일 1개는 선택한 티켓에 해당 판정이 없어 산출물만 받습니다"] and not p.errors


def test_former_other_ticket_applicable_for_bv():
    bvf = BVB.replace("PartB", "PartF")
    assert "EX-203" in plan_option(RND, [bvf], ["EX-203"]).applicable
    assert not plan_option(RND, [bvf], ["EX-203"]).errors
    assert "EX-203" not in plan_option(RND, [BVB], ["EX-203"]).applicable  # PartB에는 EX-203 단독 행 없음


def test_no_files():
    assert plan_option(RND, [], ["EX-207"]).errors == ["PDF를 선택하세요"]
