"""1차: 원본 PDF 쪽 텍스트 대비 page_content 누락·LaTeX 오인식."""
from kcqa.checks import CHECKS

from .conftest import chunk

BODY = "The design pressure shall be taken as the greater of the following values for bottom plating"


def _refined(chunks, pages):
    return {"documents": chunks, "metadata": {"toc_entries": []}, "_pdf_pages": pages}


def run(name, refined, **p):
    return CHECKS[name](refined, p)


def test_missing_none_passes():
    r = _refined([chunk("a", [1], "text", "## 1.2 General\n" + BODY)], {1: "1.2 General\n" + BODY})
    res = run("pdf_missing", r)
    assert res.status == "pass", res.actual
    assert "100.0%" in res.actual


def test_missing_long_segment_fails():
    lost = "Additional requirements apply where the vessel operates in ice covered waters during winter"
    r = _refined([chunk("a", [1], "text", BODY)], {1: BODY + "\n" + lost})
    res = run("pdf_missing", r)
    assert res.status == "fail", res.actual
    assert any("ice covered waters" in e["text"] for e in res.evidence)
    assert res.evidence[0]["page"] == 1


def test_missing_short_segment_review():
    r = _refined([chunk("a", [1], "text", BODY)], {1: BODY + "\nSee also Table 4"})
    res = run("pdf_missing", r)
    assert res.status == "review", res.actual


def test_missing_ignores_tiny_noise_and_uses_headers():
    c = chunk("a", [1], "text", BODY, headers={1: ["Pt X, Ch 1, Sec 10"]})
    r = _refined([c], {1: "Pt X, Ch 1, Sec 10\n" + BODY + "\n47"})  # 머리말은 headers, 쪽 번호 47은 잡음
    assert run("pdf_missing", r).status == "pass"


def test_missing_handles_html_table_and_hyphenation():
    c = chunk("t", [1], "table", "<table><tr><td>Bottom impact</td><td>pressure value</td></tr></table>")
    r = _refined([c], {1: "Bottom slam-\nming pressure value"})
    assert run("pdf_missing", r).status == "pass"


def test_missing_whole_page_without_chunks_fails():
    r = _refined([chunk("a", [1], "text", BODY)], {1: BODY, 2: BODY.replace("bottom", "side")})
    res = run("pdf_missing", r)
    assert res.status == "fail" and any(e["page"] == 2 for e in res.evidence)


def test_missing_without_source_is_review():
    r = _refined([chunk("a", [1], "text", BODY)], None)
    del r["_pdf_pages"]
    assert run("pdf_missing", r).status == "review"
    r["_pdf_pages"] = {"_error": "원본 PDF 텍스트 추출 실패: x"}
    res = run("pdf_missing", r)
    assert res.status == "review" and "추출 실패" in res.actual


def test_missing_scanned_pdf_is_review():
    r = _refined([chunk("a", [1], "text", BODY)], {1: "", 2: ""})
    assert run("pdf_missing", r).status == "review"


def test_latex_none_passes():
    r = _refined([chunk("a", [1], "text", BODY)], {1: BODY})
    res = run("latex_misread", r)
    assert res.status == "pass" and "LaTeX 없음" in res.actual


def test_latex_matching_formula_passes():
    c = chunk("a", [1], "text", r"Pressure $p = 0.5 \rho v^{2}$ where $B _{min}$ is minimum")
    r = _refined([c], {1: "Pressure p = 0.5 ρ v2 where Bmin is minimum"})
    res = run("latex_misread", r)
    assert res.status == "pass", res.actual
    assert "2개" in res.actual


def test_latex_plain_words_flagged():
    c = chunk("a", [1], "text", r"See $\mathrm{Bottom\ Plating}$ requirements")
    r = _refined([c], {1: "See Bottom Plating requirements"})
    res = run("latex_misread", r)
    assert res.status == "review" and "일반 글자" in res.actual
    assert res.evidence[0]["latex"] == r"$\mathrm{Bottom\ Plating}$"


def test_latex_not_in_pdf_flagged():
    c = chunk("a", [1], "text", r"Value $x_{1} + y$ applies")
    r = _refined([c], {1: "Value k applies to all hull plates"})
    res = run("latex_misread", r)
    assert res.status == "review" and "원본에 없음" in res.actual


def test_latex_display_and_paren_forms():
    c = chunk("a", [1, 2], "text", r"$$a = b$$ and \(c\) and \[d + e\]")
    r = _refined([c], {1: "a = b and", 2: "c and d + e"})
    res = run("latex_misread", r)
    assert res.status == "pass" and "3개" in res.actual


def test_missing_detected_even_when_phrases_repeat_elsewhere():
    s1 = "The objective of the rules is to reduce the risk of collision grounding and heavy weather damage"
    s2 = "Owners shall act to reduce the risk of fire and of collision grounding and similar events on board"
    cut = "The objective of the rules heavy weather damage"
    r = _refined([chunk("a", [1], "text", cut + "\n" + s2)], {1: s1 + "\n" + s2})
    res = run("pdf_missing", r)
    assert res.status in ("fail", "review"), res.actual
    assert any("reduce the risk" in e["text"] for e in res.evidence)


def test_missing_reordered_block_is_not_missing():
    a = "Section one text describes bridge design and workstation arrangement in detail"
    b = "Section two text covers navigation equipment and alarm systems on the bridge"
    r = _refined([chunk("a", [1], "text", b + "\n" + a)], {1: a + "\n" + b})
    assert run("pdf_missing", r).status == "pass"
