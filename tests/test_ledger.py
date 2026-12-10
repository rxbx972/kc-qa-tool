import threading

import openpyxl

from kcqa.analyzer import CheckOutcome, analyze, combine
from kcqa.ledger import Ledger, ledger_path
from kcqa.report import NOTICE
from kcqa.rounds.v1_0_0_2 import ROUND as RND, ROWS

GOOD = "VA-RULES_Pt4_Ch9_sample.pdf"


def _common(doc):
    return next(r for r in ROWS if r.doc_key == doc and r.pages == "전체")


def test_partial_update_keeps_other_tickets(tmp_path, refined):
    led = Ledger(tmp_path / "l.json", RND)
    led.update("r1", GOOD, "VA_Pt4_Ch9", analyze(RND, "VA_Pt4_Ch9", refined))
    n = len(led.entries["VA_Pt4_Ch9"]["checks"])
    led.update("r2", GOOD, "VA_Pt4_Ch9", analyze(RND, "VA_Pt4_Ch9", refined, {"EX-210"}))
    after = led.entries["VA_Pt4_Ch9"]["checks"]
    assert len(after) == n  # 다른 티켓 확인이 지워지지 않음
    assert {k for k, v in after.items() if v["run_id"] == "r2"} == \
        {k for k, v in after.items() if v["ticket"] == "EX-210"}


def test_row_verdict_recomputed_from_latest(tmp_path, refined):
    row = _common("VA_Pt4_Ch9")  # 재검증, 확인 2개 (EX-211, EX-210)
    led = Ledger(tmp_path / "l.json", RND)
    r1 = analyze(RND, "VA_Pt4_Ch9", refined, {"EX-211"})
    led.update("r1", GOOD, "VA_Pt4_Ch9", r1)
    led.update("r2", GOOD, "VA_Pt4_Ch9", [combine(row, [CheckOutcome(1, "untitled_dotted", "EX-210", "fail", "x")])])
    got = led.row_results("VA_Pt4_Ch9")[0]
    assert got.status == "fail" and got.verdict == "Fail"
    assert [c.ticket for c in got.checks] == ["EX-211", "EX-210"]
    raw = led.entries["VA_Pt4_Ch9"]["checks"]
    assert sorted(v["run_id"] for v in raw.values()) == ["r1", "r1", "r2"]  # 공통 EX-211 + 표지 EX-211 + EX-210


def test_rounds_are_separate(tmp_path):
    assert ledger_path(tmp_path, "v1_0_0_2") == tmp_path / "ledger" / "v1_0_0_2.json"


def test_ledger_persists_and_xlsx(tmp_path, refined):
    Ledger(tmp_path / "l.json", RND).update("r1", "a.pdf", "VA_Pt3_Ch10", analyze(RND, "VA_Pt3_Ch10", refined))
    led = Ledger(tmp_path / "l.json", RND)
    assert len(led.row_results("VA_Pt3_Ch10")) == 4
    wb = openpyxl.load_workbook(led.write_xlsx(tmp_path / "cum.xlsx"))
    assert wb["요약"]["A1"].value == NOTICE
    assert len(wb.sheetnames) == 2 + len(RND.ticket_ids())
    opts = [r for r in wb["검증 옵션"].iter_rows(values_only=True) if str(r[0])[:2] in ("2_", "5_")]
    assert [r[:3] for r in opts] == [("2_EX-201", "목차 데이터 적재", "EX-201"),
                                     ("5_EX-204", "목차 데이터 적재", "EX-204")]
    rows = list(wb["9_EX-211"].iter_rows(min_row=2, values_only=True))
    assert {r[1] for r in rows} == {"a.pdf"} and len(rows) == 3


def test_same_doc_later_upload_wins(tmp_path, refined):
    led = Ledger(tmp_path / "l.json", RND)
    res = analyze(RND, "VA_Pt3_Ch10", refined)
    led.update("r1", "first.pdf", "VA_Pt3_Ch10", res)
    led.update("r1", "second.pdf", "VA_Pt3_Ch10", res)
    assert led.entries["VA_Pt3_Ch10"]["filename"] == "second.pdf"


def test_concurrent_updates_do_not_lose_docs(tmp_path, refined):
    p = tmp_path / "l.json"
    docs = ["VA_Pt3_Ch10", "VA_Pt4_Ch2", "VA_Pt4_Ch6", "VA_Pt4_Ch8"]
    res = {d: analyze(RND, d, refined) for d in docs}
    ths = [threading.Thread(target=lambda d=d: Ledger(p, RND).update("r", d + ".pdf", d, res[d])) for d in docs]
    [t.start() for t in ths]
    [t.join() for t in ths]
    assert sorted(Ledger(p, RND).entries) == sorted(docs)


def test_summary(tmp_path, refined):
    led = Ledger(tmp_path / "l.json", RND)
    assert led.summary() == {"docs": 0, "docs_total": len(RND.docs), "updated_at": None}
    led.update("r1", GOOD, "VA_Pt4_Ch9", analyze(RND, "VA_Pt4_Ch9", refined))
    s = Ledger(tmp_path / "l.json", RND).summary()
    assert s["docs"] == 1 and s["docs_total"] == 12 and s["updated_at"]


def test_ledger_sheet_shows_run_id_per_row(tmp_path, refined):
    from kcqa.analyzer import analyze as an
    led = Ledger(tmp_path / "l.json", RND)
    doc = "VA_Pt4_Ch2"  # 전체 행에 EX-211·EX-210 확인이 섞여 있음
    led.update("run-A", "a.pdf", doc, an(RND, doc, refined))
    led.update("run-B", "a.pdf", doc, an(RND, doc, refined, {"EX-210"}))  # 일부 티켓만 다시
    wb = openpyxl.load_workbook(led.write_xlsx(tmp_path / "cum.xlsx"))
    head = [c.value for c in wb["9_EX-211"][1]]
    col = head.index("실행 ID")
    assert head[-1] == "근거" and col == len(head) - 2
    ids = {r[col] for r in wb["9_EX-211"].iter_rows(min_row=2, values_only=True)}
    assert "run-A" in ids and "run-A, run-B" in ids  # EX-211만 있는 행은 A, EX-210도 섞인 행은 둘 다
    assert all(r[col] == "run-B" or "run-B" in r[col]
               for r in wb["8_EX-210"].iter_rows(min_row=2, values_only=True))


def test_run_sheet_has_no_run_id_column(tmp_path, refined):
    from kcqa.report import ReportDoc, write_report
    p = write_report(tmp_path / "s.xlsx", RND, [ReportDoc("a", "VA_Pt3_Ch10", analyze(RND, "VA_Pt3_Ch10", refined))],
                     ["EX-211"], {})
    assert "실행 ID" not in [c.value for c in openpyxl.load_workbook(p)["9_EX-211"][1]]


def test_old_ticket_names_follow_current_assignment(tmp_path, refined):
    led = Ledger(tmp_path / "l.json", RND)
    key = "VC_part-3"
    led.update("r1", "a.pdf", key, analyze(RND, key, refined))
    for c in led.entries[key]["checks"].values():
        if c["ticket"] == "EX-206":
            c["ticket"] = "기타"  # 티켓을 나누기 전에 저장된 누적
    led._save()
    res = Ledger(tmp_path / "l.json", RND).row_results(key)
    assert "기타" not in {c.ticket for rr in res for c in rr.checks}
    assert any(c.ticket == "EX-206" for rr in res for c in rr.checks)
