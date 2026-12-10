from datetime import datetime

import openpyxl

from kcqa.analysis import run_analysis
from kcqa.jobs import start_run
from kcqa.ledger import Ledger, ledger_path
from kcqa.rounds.v1_0_0_2 import ROUND as RND, match_doc
from kcqa.runstore import RunStore

from .test_jobs import GOOD, FakeClient

NOW = datetime(2026, 12, 9, 14, 30, 5)


def _run(tmp_path, files, option=None):
    store = RunStore(tmp_path / "runs")
    run = start_run(files, FakeClient(), store.root, user="alice", option=option, match_doc=match_doc,
                    background=False, on_saved=store.save)
    return store, run


def test_run_analysis_writes_sheet_and_ledger(tmp_path):
    store, run = _run(tmp_path, [(GOOD, b"1")], {"round": "v1_0_0_2", "tickets": ["EX-211"]})
    sheet = run_analysis(run, RND, ["EX-211"], "alice", tmp_path, store, now=NOW)
    assert sheet["name"] == f"KC_v1.0.0_2차_결과_{run.id}_20261209-143005.xlsx"
    wb = openpyxl.load_workbook(run.dir / sheet["name"])
    assert wb.sheetnames == ["요약", "검증 옵션", "9_EX-211"]
    assert run.sheets == [sheet] and run.option == {"round": "v1_0_0_2", "tickets": ["EX-211"]}
    assert run.items[0].counts and sum(run.items[0].counts.values()) == 3
    assert Ledger(ledger_path(tmp_path, "v1_0_0_2"), RND).entries["VA_Pt3_Ch10"]["run_id"] == run.id
    assert RunStore(tmp_path / "runs").restore() == 1


def test_sheet_name_unique(tmp_path):
    store, run = _run(tmp_path, [(GOOD, b"1")])
    a = run_analysis(run, RND, ["EX-211"], "u", tmp_path, store, now=NOW)
    b = run_analysis(run, RND, ["EX-211"], "u", tmp_path, store, now=NOW)
    assert b["name"] == a["name"][:-5] + "_2.xlsx"
    assert (run.dir / b["name"]).exists() and len(run.sheets) == 2


def test_reanalysis_converts_no_option_run(tmp_path):
    store, run = _run(tmp_path, [(GOOD, b"1")])
    assert run.option is None
    run_analysis(run, RND, ["EX-210"], "bob", tmp_path, store, now=NOW)
    assert run.option == {"round": "v1_0_0_2", "tickets": ["EX-210"]}
    assert run.items[0].doc_key == "VA_Pt3_Ch10"
    assert store.cleanup(datetime(2027, 1, 30)) == []
    assert run.sheets[0]["user"] == "bob"


def test_duplicate_uploads_each_get_rows(tmp_path):
    store, run = _run(tmp_path, [(GOOD, b"1"), (GOOD, b"2")])
    s = run_analysis(run, RND, ["EX-211"], "u", tmp_path, store, now=NOW)
    rows = list(openpyxl.load_workbook(run.dir / s["name"])["9_EX-211"].iter_rows(min_row=2, values_only=True))
    assert {r[1] for r in rows} == {run.items[0].folder, run.items[1].folder}


def test_failed_item_listed(tmp_path):
    bad = "VA-RULES_Pt7_Ch2_sample.pdf"
    store = RunStore(tmp_path / "runs")
    run = start_run([(GOOD, b"1"), (bad, b"2")], FakeClient(fail_names=[bad]), store.root, background=False,
                    on_saved=store.save)
    s = run_analysis(run, RND, ["EX-211"], "u", tmp_path, store, now=NOW)
    summary = list(openpyxl.load_workbook(run.dir / s["name"])["요약"].iter_rows(values_only=True))
    assert any("파싱 결과 없음" in str(r) for r in summary)


def test_round1_compares_with_saved_pdf_text(tmp_path):
    from kcqa.rounds.v1_0_0_1 import ROUND as R1

    from .pdfmake import make_pdf
    lost = "Additional requirements apply where the vessel operates in ice covered waters during winter"
    store, run = _run(tmp_path, [(GOOD, make_pdf(["Part 3 Structure", lost]))])
    sheet = run_analysis(run, R1, ["데이터 누락", "LaTeX"], "alice", tmp_path, store, now=NOW)
    wb = openpyxl.load_workbook(run.dir / sheet["name"])
    assert wb.sheetnames == ["요약", "검증 옵션", "1_데이터 누락", "2_LaTeX", "후보"]
    cand = list(wb["후보"].iter_rows(values_only=True))
    assert cand[0][:6] == ("문서", "티켓", "쪽", "종류", "단어 수", "내용")
    assert any("ice covered waters" in str(r[5]) and r[2] == 2 and r[3] == "누락" for r in cand[1:])
    led = Ledger(ledger_path(tmp_path, "v1_0_0_1"), R1).row_results("VA_Pt3_Ch10")
    miss = next(r for r in led if r.row.tickets == "데이터 누락")
    assert miss.verdict == "Fail" and "2쪽" in miss.actual
    assert any("ice covered waters" in e["text"] for e in miss.evidence)


def test_round1_without_pdf_text_is_review(tmp_path):
    from kcqa.rounds.v1_0_0_1 import ROUND as R1
    store, run = _run(tmp_path, [(GOOD, b"1")])
    (run.dir / run.items[0].folder / "source_pages.json").unlink()
    run_analysis(run, R1, ["데이터 누락"], "alice", tmp_path, store, now=NOW)
    res = Ledger(ledger_path(tmp_path, "v1_0_0_1"), R1).row_results("VA_Pt3_Ch10")
    assert res[0].verdict == "검토 필요" and "이전 실행" in res[0].actual
