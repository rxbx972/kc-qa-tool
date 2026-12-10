import json

import openpyxl

from kcqa.analyzer import analyze, analyze_rows, combine, verdict_for
from kcqa.report import NOTICE, ReportDoc, sheet_name, write_report
from kcqa.rounds.base import Row
from kcqa.rounds.v1_0_0_2 import DOCS, ROUND as RND, ROWS


def test_verdict_labels():
    assert verdict_for("재검증", "pass") == "Pass"
    assert verdict_for("재검증", "fail") == "Fail"
    assert verdict_for("재검증", "review") == "검토 필요"
    assert verdict_for("잔존 확인", "pass") == "재현"
    assert verdict_for("잔존 확인", "fail") == "재현 안 됨"
    assert verdict_for("결함 아님", "fail") == "확인됨"
    assert verdict_for("확인 필요", "pass") == "개발 확인 필요"
    assert verdict_for("결함 아님 5", "pass") == "확인됨"  # QA 문서 구분 칸: 근거 번호 붙음
    assert verdict_for("결함 아님 2·3", "fail") == "확인됨"


def _rows():
    return [
        Row("VA_Pt3_Ch10", "5", "EX-211", "재검증", "exp a",
            [("heading", {"page": 5, "clause": "2", "level": 4}),
             ("heading", {"page": 5, "clause": "2.1", "level": 5})]),
        Row("VA_Pt3_Ch10", "5", "EX-204", "재검증", "exp b",
            [("heading", {"page": 5, "clause": "2.1", "level": 6})]),
        Row("VA_Pt3_Ch10", "전체", "EX-210", "재검증", "exp c", [("untitled_dotted", {})]),
    ]


def test_analyze_fixture(refined):
    res = analyze_rows(_rows(), refined)
    assert [r.verdict for r in res] == ["Pass", "Fail", "검토 필요"]
    assert " / " in res[0].actual
    assert res[0].evidence


def test_check_exception_becomes_review(refined):
    rows = [Row("VA_Pt3_Ch10", "5", "X", "재검증", "e", [("in_table", {"page": 5})])]  # text 누락
    res = analyze_rows(rows, refined)
    assert res[0].verdict == "검토 필요" and "오류" in res[0].actual


def test_ticket_filter_runs_only_selected(refined):
    row = next(r for r in ROWS if r.doc_key == "VA_Pt4_Ch2" and r.pages == "전체")
    res = analyze_rows([row], refined, tickets={"EX-210"})
    assert [c.name for c in res[0].checks] == ["untitled_dotted"]
    assert analyze_rows([row], refined, tickets={"EX-201"}) == []


def test_combine_matches_full_run(refined):
    row = next(r for r in ROWS if r.doc_key == "VA_Pt4_Ch2" and r.pages == "전체")
    full = analyze_rows([row], refined)[0]
    again = combine(row, list(reversed(full.checks)))
    assert (again.verdict, again.actual, again.status) == (full.verdict, full.actual, full.status)


def test_report_keeps_duplicate_uploads(tmp_path, refined):
    rows = analyze(RND, "VA_Pt3_Ch10", refined)
    docs = [ReportDoc("A", "VA_Pt3_Ch10", rows), ReportDoc("A_2", "VA_Pt3_Ch10", rows)]
    p = write_report(tmp_path / "d.xlsx", RND, docs, RND.ticket_ids(), {"실행자": "j", "시각": "t"})
    labels = {r[1] for r in openpyxl.load_workbook(p)["9_EX-211"].iter_rows(min_row=2, values_only=True)}
    assert labels == {"A", "A_2"}


def data_meta_ok(p):
    m = json.loads(p.with_suffix(".json").read_text(encoding="utf-8"))["meta"]
    return m["options"][1] == {"tab": "9_EX-211", "id": "EX-211", "scope": "목차 데이터 적재",
                               "ticket": "EX-211", "vendor": "VA", "desc": "level 규칙, 표지 Part·Chapter 한 청크"}


def test_write_report_tabs(tmp_path, refined):
    res = [ReportDoc("VA_Pt3_Ch10_x", "VA_Pt3_Ch10",
                     analyze(RND, "VA_Pt3_Ch10", refined, {"EX-211", "EX-210"}))]
    p = write_report(tmp_path / "s.xlsx", RND, res, ["EX-211", "EX-210"],
                     {"실행자": "alice", "시각": "2026-12-09 14:10"},
                     failed={"VB_x": "파싱 FAILED"}, unmatched=["random.pdf"])
    wb = openpyxl.load_workbook(p)
    assert wb.sheetnames == ["요약", "검증 옵션", "8_EX-210", "9_EX-211"]
    ws = wb["요약"]
    assert ws["A1"].value == NOTICE
    assert [ws.cell(r, 1).value for r in range(2, 7)] == ["QA 차수", "기준 수정일", "고른 티켓", "실행자", "시각"]
    assert ws.cell(2, 2).value == "v1.0.0 2차" and ws.cell(4, 2).value == "EX-210, EX-211"
    opt = [list(r) for r in wb["검증 옵션"].iter_rows(values_only=True)]
    assert opt[0] == ["탭", "범위", "티켓", "대상 문서", "확인 내용", "행 수"]
    assert opt[2] == ["9_EX-211", "목차 데이터 적재", "EX-211", "VA", "level 규칙, 표지 Part·Chapter 한 청크", 3]
    assert opt[1][0] == "8_EX-210" and len(opt) == 3
    assert data_meta_ok(p)
    summary = [[c.value for c in r] for r in ws.iter_rows()]
    assert any("골든셋 아님" in str(r) for r in summary)
    assert any("파싱 FAILED" in str(r) for r in summary)
    t = wb["9_EX-211"]
    assert [c.value for c in t[1]][:8] == ["벤더", "문서", "쪽", "티켓", "구분", "기대 결과", "실제 결과", "판정"]
    assert t.max_row == 4  # 1쪽 행 2개(헤딩 level·표지 한 청크) + 5쪽 행 (EX-210 전용 행 제외)
    data = json.loads(p.with_suffix(".json").read_text(encoding="utf-8"))
    assert data["meta"]["실행자"] == "alice"
    assert data["documents"][0]["label"] == "VA_Pt3_Ch10_x"
    assert data["documents"][0]["rows"][0]["drive_url"] == DOCS["VA_Pt3_Ch10"].drive_url


def test_sheet_name_format():
    from datetime import datetime
    assert sheet_name(RND, "20261209-141000-ab12", datetime(2026, 12, 9, 14, 30, 5)) == \
        "KC_v1.0.0_2차_결과_20261209-141000-ab12_20261209-143005.xlsx"
