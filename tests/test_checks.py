from kcqa.checks import CHECKS, norm

from .conftest import chunk, toc


def run(name, refined, **params):
    return CHECKS[name](refined, params)


def test_norm_strips_leaders():
    assert norm("5.1 General ......99") == "5.1 general 99"
    assert norm("5.1 General…99") == "5.1 general 99"


def test_heading_pass(refined):
    r = run("heading", refined, page=5, clause="2.1", level=5)
    assert r.status == "pass"
    assert any(e.get("chunk_id") == "c-21" for e in r.evidence)


def test_heading_by_text(refined):
    assert run("heading", refined, page=1, text="Part 3 Structure", level=1).status == "pass"


def test_heading_wrong_level(refined):
    r = run("heading", refined, page=5, clause="2.1", level=6)
    assert r.status == "fail"
    assert "level 5" in r.actual


def test_heading_missing_page(refined):
    r = run("heading", refined, page=99, clause="2.1")
    assert r.status == "fail"
    assert "99쪽 없음" in r.actual


def test_heading_absent(refined):
    r = run("heading", refined, page=40, clause="2.2.4")
    assert r.status == "fail"


def test_not_in_headers_pass(refined):
    r = run("not_in_headers", refined, page=39, text="2.3.3 Longitudinal strength", keep_prefix="Pt X")
    assert r.status == "pass"


def test_not_in_headers_fail_when_still_header(refined):
    refined["documents"][6]["meta_data"]["page_meta"][0]["headers"].append("2.3.3 Longitudinal strength")
    r = run("not_in_headers", refined, page=39, text="2.3.3 Longitudinal strength")
    assert r.status == "fail"


def test_in_headers_pass(refined):
    r = run("in_headers", refined, page=29,
            lines=["Part 4 Systems and Equipment", "Chapter 6 Pipe Systems"],
            no_heading="Part 4 Chapter 6", body_starts="the unit has been tested")
    assert r.status == "pass"


def test_in_table_last_row_pass(refined):
    assert run("in_table", refined, page=3, text="1.1 Introduction", require_is_toc=True).status == "pass"


def test_in_table_fail_when_in_text(refined):
    refined["documents"].append(
        {"page_content": "1.1 Introduction 48",
         "meta_data": {"chunk_id": "x", "item_label": "text", "page_number": [3], "page_meta": []}})
    assert run("in_table", refined, page=3, text="1.1 Introduction").status == "fail"


def test_text_remains_reproduced(refined):
    assert run("text_remains", refined, page=40, text="2.2.4").status == "pass"
    assert run("text_remains", refined, page=40, text="nope").status == "fail"


def test_text_absent(refined):
    assert run("text_absent", refined, page=40, text="5.3 Example renewal").status == "pass"


def test_va_levels_pass(refined):
    assert run("va_levels", refined).status == "pass"


def test_va_levels_wrong(refined):
    refined["metadata"]["toc_entries"][4]["level"] = 6
    r = run("va_levels", refined)
    assert r.status == "fail" and "2.1" in r.actual


def test_no_level7(refined):
    assert run("no_level7", refined).status == "pass"
    refined["metadata"]["toc_entries"].append(toc(7, "2.1.1.1.1", "Deep", [5], "c-21"))
    r = run("no_level7", refined)
    assert r.status == "fail" and "level 7" in r.actual


def test_chapter_hierarchy(refined):
    assert run("chapter_hierarchy", refined).status == "pass"
    refined["documents"][1]["meta_data"]["hierarchy"] = None
    assert run("chapter_hierarchy", refined).status == "fail"


def test_untitled_dotted_candidates(refined):
    r = run("untitled_dotted", refined)
    assert r.status == "review"
    lines = [e["line"] for e in r.evidence]
    assert any(l.startswith("2.2.4") for l in lines)
    assert not any(l.startswith("2.5 m") or "$" in l for l in lines)


def test_untitled_dotted_pass_when_heading(refined):
    refined["metadata"]["toc_entries"].append(toc(5, "2.2.4", "The arrangement of", [40], "c-40"))
    assert run("untitled_dotted", refined).status == "pass"


def test_list_numbers_unchanged(refined):
    assert run("list_numbers_unchanged", refined).status == "pass"
    refined["metadata"]["toc_entries"].append(toc(5, "a)", "first item", [40], "c-40"))
    assert run("list_numbers_unchanged", refined).status == "review"


def test_same_level(refined):
    assert run("same_level", refined, page=5, clauses=["2", "2.1"]).status == "fail"
    refined["metadata"]["toc_entries"][4]["level"] = 4
    assert run("same_level", refined, page=5, clauses=["2", "2.1"]).status == "pass"


def test_no_fake_toc(refined):
    assert run("no_fake_toc", refined, page=[2]).status == "pass"
    refined["metadata"]["toc_entries"].append(toc(1, None, "", [2], "c-part", part="B"))
    assert run("no_fake_toc", refined, page=[2]).status == "fail"


def test_no_fake_toc_other_rows_review(refined):
    assert run("no_fake_toc", refined, page=[5]).status == "review"


def test_has_headers(refined):
    assert run("has_headers", refined, page=29).status == "pass"
    assert run("has_headers", refined, page=40).status == "fail"


def test_manual_is_review(refined):
    r = run("manual", refined, page=5)
    assert r.status == "review" and r.evidence


def _real_shape():
    """실제 출력 모양: 구조어(Part/Chapter/Section)는 title에서 빠지고 part·chapter·section 필드로."""
    from .conftest import chunk
    return {
        "documents": [
            chunk("r1", [1, 2], "text", "# Part 3 Structure\n## Chapter 10 Additional rules\nThe content"),
            chunk("r5", [5], "text", "### SECTION 2 BOTTOM IMPACT\n#### 1 General", hierarchy="r1"),
        ],
        "metadata": {"toc_entries": [
            toc(1, None, "RULES FOR CLASSIFICATION", [1], "r0"),
            toc(1, None, "Structure", [1, 2], "r1", part="3"),
            toc(2, None, "Additional rules", [1, 2], "r1", part="3", chapter="10"),
            toc(3, None, "CONTENTS", [1, 2], "r1", part="3", chapter="10"),
            toc(3, None, "BOTTOM IMPACT", [5], "r5", part="3", chapter="10", section="2"),
            toc(4, None, "Symbols", [5], "r5", part="3", chapter="10", section="2"),
            toc(4, "1", "General", [5], "r5", part="3", chapter="10", section="2"),
        ]},
    }


def test_real_shape_part_chapter_heading():
    r = _real_shape()
    assert run("heading", r, page=1, text="Part 3 Structure", level=1).status == "pass"
    assert run("heading", r, page=1, text="Chapter 10 Additional rules", level=2).status == "pass"
    assert run("heading", r, page=5, text="Section 2 Bottom impact", level=3).status == "pass"


def test_real_shape_va_levels_and_hierarchy():
    r = _real_shape()
    res = run("va_levels", r)
    assert res.status == "pass", res.actual
    assert "4행" in res.actual  # Part·Chapter·Section·`1` (CONTENTS·Symbols는 대상 아님)
    ch = run("chapter_hierarchy", r)  # Part·Chapter 같은 청크 → hierarchy 확인 불가
    assert ch.status == "pass"
    assert "확인 불가" in ch.actual and "= Part 청크" not in ch.actual


def test_chapter_hierarchy_mixed_same_and_separate(refined):
    from .conftest import chunk
    r = _real_shape()
    # 별도 청크 Chapter 하나 추가: hierarchy가 Part 청크를 가리키면 검증된 것으로 센다
    r["documents"].append(chunk("r9", [9], "text", "## Chapter 11 X", hierarchy="r1"))
    r["metadata"]["toc_entries"].append(toc(2, None, "X", [9], "r9", part="3", chapter="11"))
    res = run("chapter_hierarchy", r)
    assert res.status == "pass", res.actual
    assert "1/1" in res.actual and "같은 청크 1건" in res.actual
    r["documents"][-1]["meta_data"]["hierarchy"] = None
    assert run("chapter_hierarchy", r).status == "fail"


def test_real_shape_wrong_section_level():
    r = _real_shape()
    r["metadata"]["toc_entries"][4]["level"] = 4
    assert run("va_levels", r).status == "fail"


def test_norm_strips_html_tags():
    assert norm("<tr><td></td><td>9.1</td><td>General.........40</td></tr>") == "9.1 general 40"
    assert norm("a&amp;b&nbsp;c") == "a&b c"


def test_in_table_html_last_row():
    from .conftest import chunk
    r = {"documents": [chunk("t", [23], "table",
                             "<table><tbody><tr><td>8 X</td><td>..38</td></tr>"
                             "<tr><td></td><td>9.1</td><td>General.....40</td></tr></tbody></table>",
                             is_toc=True)],
         "metadata": {"toc_entries": []}}
    res = run("in_table", r, page=23, text="9.1 General", require_is_toc=True)
    assert res.status == "pass", res.actual


def test_untitled_dotted_skips_level7_clauses(refined):
    # VA: 점 3개 조항 = level 7 → 6단 초과는 본문 (EX-210 알려진 제약)
    refined["documents"].append(chunk("c-l7", [40], "text", "4.2.1.6 An example clause shall be provided"))
    r = run("untitled_dotted", refined)
    assert not any(e.get("clause") == "4.2.1.6" for e in r.evidence)
    assert "level 7" in r.actual


def test_untitled_dotted_skips_toc_lines(refined):
    # 목차 줄(점 리더 + 쪽 번호)은 조항이 아님
    refined["documents"].append(chunk("c-toc", [40], "text",
        "2.1 Strength requirements in the intact flooded condition.........................32\n"
        "3.2 Model tests for the determination of green water ingress in open cargo\n"
        "holds...........................................................................33\n"
        "3.6 Cargo hold bilge dewatering system and freeing ports......................... 35"))
    r = run("untitled_dotted", refined)
    assert not any(e.get("clause") in ("2.1", "3.2", "3.6") for e in r.evidence)


def test_cover_same_chunk_pass_when_one_chunk_hierarchy_null():
    r = _real_shape()
    res = run("cover_same_chunk", r)
    assert res.status == "pass", res.actual
    assert "한 청크" in res.actual and "null" in res.actual


def test_cover_same_chunk_fail_when_hierarchy_set():
    r = _real_shape()
    r["documents"][0]["meta_data"]["hierarchy"] = "r0"
    assert run("cover_same_chunk", r).status == "fail"


def test_cover_same_chunk_fail_when_split(refined):
    res = run("cover_same_chunk", refined)  # Part·Chapter가 서로 다른 청크
    assert res.status == "fail" and "다른 청크" in res.actual


def test_cover_same_chunk_review_without_cover():
    r = _real_shape()
    r["metadata"]["toc_entries"] = [t for t in r["metadata"]["toc_entries"] if not t.get("chapter")]
    assert run("cover_same_chunk", r).status == "review"


def test_header_remains(refined):
    assert run("header_remains", refined, page=39, text="Pt X, Ch 1").status == "pass"
    assert run("header_remains", refined, page=39, text="2.3.3 Longitudinal").status == "fail"
    assert run("header_remains", refined, page=99, text="x").status == "fail"
