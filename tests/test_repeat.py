"""같은 문서를 여러 번 파싱했을 때 판정 행별 일관성·결함 발생 빈도."""
import openpyxl

from kcqa.analyzer import CheckOutcome, analyze, combine
from kcqa.ledger import Ledger
from kcqa.repeat import Sample, repeat_rows
from kcqa.report import ReportDoc, write_report
from kcqa.rounds.v1_0_0_2 import ROUND as RND

DOC = "VA_Pt3_Ch10"


def _flip(results, i, status):
    """i번째 행의 모든 확인을 status로 바꾼 결과 (다른 파싱 결과를 흉내)."""
    out = list(results)
    rr = out[i]
    out[i] = combine(rr.row, [CheckOutcome(c.index, c.name, c.ticket, status, "x") for c in rr.checks])
    return out


def test_repeat_rows_counts_and_rates():
    row = RND.rows_for(DOC)[0]  # 재검증
    rows = repeat_rows(RND, [(DOC, row, [Sample("a", "pass"), Sample("b", "fail"), Sample("c", "pass")])])
    r = rows[0]
    assert r["n"] == 3 and r["by_verdict"] == "Pass 2 · Fail 1"
    assert r["consistency"] == "67% (2/3)" and r["defect"] == "1/3 (33%)"
    assert r["samples"] == "a: Pass; b: Fail; c: Pass"


def test_single_sample_is_not_repeat():
    row = RND.rows_for(DOC)[0]
    assert repeat_rows(RND, [(DOC, row, [Sample("a", "pass")])]) == []


def test_defect_not_counted_for_non_defect_kind():
    row = next(r for r in RND.rows if r.kind.startswith("결함 아님"))
    r = repeat_rows(RND, [(row.doc_key, row, [Sample("a", "pass"), Sample("b", "fail")])])[0]
    assert r["defect"] == "-" and r["consistency"] == "100% (2/2)"  # 둘 다 '확인됨'


def test_remain_kind_defect_is_reproduced():
    row = next(r for r in RND.rows if r.kind == "잔존 확인")
    r = repeat_rows(RND, [(row.doc_key, row, [Sample("a", "pass"), Sample("b", "fail")])])[0]
    assert r["defect"] == "1/2 (50%)"  # 재현 = 결함 남음


def test_analysis_sheet_has_repeat_tab(tmp_path, refined):
    res = analyze(RND, DOC, refined)
    docs = [ReportDoc("A", DOC, res), ReportDoc("A_2", DOC, _flip(res, 0, "fail")), ReportDoc("A_3", DOC, res)]
    p = write_report(tmp_path / "s.xlsx", RND, docs, RND.ticket_ids(), {})
    wb = openpyxl.load_workbook(p)
    assert "반복 실행" in wb.sheetnames
    rows = list(wb["반복 실행"].iter_rows(values_only=True))
    assert list(rows[0]) == ["벤더", "문서", "쪽", "티켓", "구분", "기대 결과", "횟수", "판정별",
                             "일관성", "결함 발생", "업로드별 판정"]
    assert len(rows) - 1 == len(res)  # 행마다 3회
    first = rows[1]
    assert first[6] == 3 and first[8] == "67% (2/3)" and "A_2: Fail" in first[10]
    assert all(r[8] == "100% (3/3)" for r in rows[2:])


def test_no_repeat_tab_without_duplicates(tmp_path, refined):
    p = write_report(tmp_path / "s.xlsx", RND, [ReportDoc("A", DOC, analyze(RND, DOC, refined))], RND.ticket_ids(), {})
    assert "반복 실행" not in openpyxl.load_workbook(p).sheetnames


def test_ledger_counts_uploads_across_runs(tmp_path, refined):
    res = analyze(RND, DOC, refined)
    led = Ledger(tmp_path / "l.json", RND)
    led.update("r1", "a.pdf", DOC, res)
    led.update("r2", "a.pdf", DOC, _flip(res, 0, "fail"))
    led.update("r3", "a.pdf", DOC, analyze(RND, DOC, refined, {"EX-210"}))  # 일부 티켓만: EX-211 행엔 안 셈
    wb = openpyxl.load_workbook(led.write_xlsx(tmp_path / "cum.xlsx"))
    rows = list(wb["반복 실행"].iter_rows(min_row=2, values_only=True))
    first = rows[0]
    assert first[6] == 2 and first[8] == "50% (1/2)" and first[9] == "1/2 (50%)"
    assert first[10] == "r1 · a.pdf: Pass; r2 · a.pdf: Fail"
    r210 = next(r for r in rows if r[3] == "EX-210")
    assert r210[6] == 3


def test_old_ledger_without_history_still_works(tmp_path, refined):
    led = Ledger(tmp_path / "l.json", RND)
    led.update("r1", "a.pdf", DOC, analyze(RND, DOC, refined))
    del led.entries[DOC]["history"]
    led._save()
    wb = openpyxl.load_workbook(Ledger(tmp_path / "l.json", RND).write_xlsx(tmp_path / "c.xlsx"))
    assert "반복 실행" not in wb.sheetnames


def test_reanalysis_of_same_upload_is_not_counted_twice(tmp_path, refined):
    res = analyze(RND, DOC, refined)
    led = Ledger(tmp_path / "l.json", RND)
    led.update("r1", "a.pdf", DOC, res, upload="a")
    led.update("r1", "a.pdf", DOC, _flip(res, 0, "fail"), upload="a")  # 같은 파싱 결과를 다시 분석
    assert len(led.entries[DOC]["history"]) == 1
    assert "반복 실행" not in openpyxl.load_workbook(led.write_xlsx(tmp_path / "c.xlsx")).sheetnames


def test_same_file_twice_in_one_run_counts_twice(tmp_path, refined):
    res = analyze(RND, DOC, refined)
    led = Ledger(tmp_path / "l.json", RND)
    led.update("r1", "a.pdf", DOC, res, upload="a")
    led.update("r1", "a.pdf", DOC, res, upload="a_2")
    rows = list(openpyxl.load_workbook(led.write_xlsx(tmp_path / "c.xlsx"))["반복 실행"].iter_rows(min_row=2, values_only=True))
    assert rows[0][6] == 2


def test_partial_reanalysis_keeps_other_checks(tmp_path, refined):
    led = Ledger(tmp_path / "l.json", RND)
    led.update("r1", "a.pdf", DOC, analyze(RND, DOC, refined), upload="a")
    led.update("r1", "a.pdf", DOC, analyze(RND, DOC, refined, {"EX-210"}), upload="a")
    led.update("r2", "a.pdf", DOC, analyze(RND, DOC, refined), upload="a")
    rows = list(openpyxl.load_workbook(led.write_xlsx(tmp_path / "c.xlsx"))["반복 실행"].iter_rows(min_row=2, values_only=True))
    assert rows[0][6] == 2  # r1은 일부만 다시 분석했어도 전체 확인이 남아 있어 그대로 셈
