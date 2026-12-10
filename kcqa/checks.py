"""refined.json 검사 함수 (설계 문서 5절 T1~T8).

모든 검사는 `fn(refined: dict, params: dict) -> CheckResult`.
status: pass / fail / review. 애매하면 review — 근거 없이 pass 하지 않는다.
"""
from __future__ import annotations

import difflib
import html
import re
import unicodedata
from collections import Counter
from dataclasses import dataclass, field
from typing import Callable, Dict, Iterable, List, Optional

MAX_EVIDENCE = 200


@dataclass
class CheckResult:
    status: str  # "pass" | "fail" | "review"
    actual: str
    evidence: List[dict] = field(default_factory=list)


# ---------------------------------------------------------------- helpers

_LEADER = re.compile(r"(?:\s*\.\s*){3,}|…+|·{3,}")


_TAG = re.compile(r"<[^>]+>")


def norm(s: Optional[str]) -> str:
    s = _TAG.sub(" ", s or "")  # 표 청크는 HTML(<td>…)
    s = html.unescape(s).replace(" ", " ")
    s = _LEADER.sub(" ", s)
    s = re.sub(r"[#|*]", " ", s)
    s = re.sub(r"\s+", " ", s)
    return s.strip().lower()


def _pages(p) -> Optional[List[int]]:
    if p is None:
        return None
    if isinstance(p, (list, tuple)):
        return [int(x) for x in p]
    return [int(p)]


def _chunks(refined: dict) -> List[dict]:
    return refined.get("documents") or []


def _toc(refined: dict) -> List[dict]:
    rows = (refined.get("metadata") or {}).get("toc_entries") or []
    if rows and "_label" not in rows[0]:
        _annotate(rows)
    return rows


def _annotate(rows: List[dict]) -> None:
    """실제 출력은 구조어를 title에서 떼어 part·chapter·section 필드에 둔다
    (`Part 3 Structure` → title `Structure`, part `3`). 그 값이 새로 바뀌는 번호 없는 행을
    구조 헤딩으로 보고 `_kind`·`_label`(구조어를 붙인 표시 이름)을 단다."""
    prev = {"part": None, "chapter": None, "section": None}
    for t in rows:
        title = (t.get("title") or "").strip()
        clause = t.get("clause")
        kind = None
        if not clause:
            if t.get("section") and t.get("section") != prev["section"]:
                kind = "section"
            elif t.get("chapter") and not t.get("section") and t.get("chapter") != prev["chapter"]:
                kind = "chapter"
            elif t.get("part") and not t.get("chapter") and not t.get("section") \
                    and t.get("part") != prev["part"]:
                kind = "part"
        if kind:
            word = kind.capitalize()
            t["_label"] = title if re.match(rf"^{word}\b", title, re.I) else f"{word} {t.get(kind)} {title}".strip()
        else:
            t["_label"] = f"{clause or ''} {title}".strip()
        t["_kind"] = kind
        for k in prev:
            prev[k] = t.get(k)


def _phys_has(ch_pages: Iterable, pages: List[int]) -> bool:
    return any(int(x) in pages for x in (ch_pages or []) if x is not None)


def _printed_has(printed: Iterable, pages: List[int]) -> bool:
    want = {str(p) for p in pages}
    return any(str(x) in want for x in (printed or []) if x is not None)


def _use_printed(refined: dict, pages: List[int]) -> bool:
    """물리 쪽 번호로 찾을 수 없을 때만 인쇄 쪽 번호로 대신 찾는다."""
    return not any(_phys_has(c["meta_data"].get("page_number"), pages) for c in _chunks(refined))


def chunks_on_page(refined: dict, page) -> List[dict]:
    pages = _pages(page)
    if pages is None:
        return list(_chunks(refined))
    if not _use_printed(refined, pages):
        return [c for c in _chunks(refined) if _phys_has(c["meta_data"].get("page_number"), pages)]
    out = []
    for c in _chunks(refined):
        printed = [pm.get("printed_page_number") for pm in c["meta_data"].get("page_meta") or []]
        if _printed_has(printed, pages):
            out.append(c)
    return out


def toc_on_page(refined: dict, page) -> List[dict]:
    pages = _pages(page)
    if pages is None:
        return list(_toc(refined))
    if not _use_printed(refined, pages):
        return [t for t in _toc(refined) if _phys_has(t.get("page_number"), pages)]
    return [t for t in _toc(refined) if _printed_has(t.get("printed_page_number"), pages)]


def headers_on_page(refined: dict, page) -> List[str]:
    pages = _pages(page)
    printed_mode = _use_printed(refined, pages)
    out: List[str] = []
    for c in chunks_on_page(refined, page):
        for pm in c["meta_data"].get("page_meta") or []:
            key = pm.get("printed_page_number") if printed_mode else pm.get("page_number")
            if key is not None and (str(key) in {str(p) for p in pages}):
                for h in pm.get("headers") or []:
                    if h not in out:
                        out.append(h)
    return out


def page_exists(refined: dict, page) -> bool:
    return bool(chunks_on_page(refined, page))


def _combined(t: dict) -> str:
    return norm(t.get("_label") or f"{t.get('clause') or ''} {t.get('title') or ''}")


def _toc_ev(t: dict) -> dict:
    return {"kind": "toc", "level": t.get("level"), "clause": t.get("clause"),
            "title": (t.get("_label") or t.get("title") or "")[:120], "page": t.get("page_number"),
            "part": t.get("part"), "chapter": t.get("chapter"), "section": t.get("section"),
            "chunk_id": t.get("chunk_id")}


def _chunk_ev(c: dict, note: str = "") -> dict:
    md = c["meta_data"]
    ev = {"kind": "chunk", "label": md.get("item_label"), "page": md.get("page_number"),
          "chunk_id": md.get("chunk_id"), "text": (c.get("page_content") or "")[:160]}
    if md.get("is_toc"):
        ev["is_toc"] = True
    if note:
        ev["note"] = note
    return ev


def _pg(page) -> str:
    p = _pages(page)
    if p is None:
        return "전체"
    return f"{p[0]}쪽" if len(p) == 1 else f"{p[0]}~{p[-1]}쪽"


def _match_rows(rows: List[dict], clause: Optional[str], text: Optional[str]) -> List[dict]:
    out = []
    for t in rows:
        if clause is not None:
            if norm(t.get("clause")) == norm(clause):
                if text is None or norm(t.get("title")).startswith(norm(text)) \
                        or _combined(t).startswith(norm(text)):
                    out.append(t)
        elif text is not None:
            n = norm(text)
            if _combined(t).startswith(n) or norm(t.get("title")).startswith(n):
                out.append(t)
    return out


def _missing_page(page) -> Optional[CheckResult]:
    return CheckResult("fail", f"{_pg(page)} 없음 (파싱 결과에 해당 쪽 청크 없음)")


# ---------------------------------------------------------------- checks

def check_heading(refined: dict, p: dict) -> CheckResult:
    """T1: 헤딩(toc 행) 존재와 level. params: page?, clause? | text?, title?, level?"""
    page, clause, text, level = p.get("page"), p.get("clause"), p.get("text"), p.get("level")
    if clause is not None and p.get("title"):
        text = p["title"]
    label = " ".join(x for x in [clause, p.get("title") if clause else text] if x)
    if page is not None and not page_exists(refined, page):
        return _missing_page(page)
    rows = _match_rows(toc_on_page(refined, page), clause, text)
    if not rows:
        needle = norm(clause if clause is not None else text)
        where = [_chunk_ev(c) for c in chunks_on_page(refined, page)
                 if needle and needle in norm(c.get("page_content"))][:5]
        hdr = [h for h in headers_on_page(refined, page) if needle and needle in norm(h)] \
            if page is not None else []
        msg = f"`{label}` 헤딩·toc 행 없음 ({_pg(page)})"
        if hdr:
            msg += " — 머리말(headers)에 있음"
        elif where:
            msg += f" — {where[0]['label']} 청크 본문에 있음"
        return CheckResult("fail", msg, where + [{"kind": "header", "text": h} for h in hdr])
    ev = [_toc_ev(t) for t in rows]
    if level is None:
        return CheckResult("pass", f"`{label}` 헤딩 + toc 행 (level {rows[0].get('level')})", ev)
    if any(t.get("level") == level for t in rows):
        return CheckResult("pass", f"`{label}` level {level}", ev)
    got = ", ".join(str(t.get("level")) for t in rows)
    return CheckResult("fail", f"`{label}` level {got} (기대 {level})", ev)


def check_not_in_headers(refined: dict, p: dict) -> CheckResult:
    """T2: 문구가 headers에서 빠지고 헤딩 + toc 행. keep_prefix 머리말은 유지."""
    page, text, keep = p["page"], p["text"], p.get("keep_prefix")
    if not page_exists(refined, page):
        return _missing_page(page)
    hdrs = headers_on_page(refined, page)
    n = norm(text)
    in_hdr = [h for h in hdrs if n in norm(h) or (norm(h) and norm(h) in n and len(norm(h)) > 4)]
    rows = _match_rows(toc_on_page(refined, page), None, text)
    ev = [{"kind": "header", "text": h} for h in hdrs] + [_toc_ev(t) for t in rows]
    problems = []
    if in_hdr:
        problems.append("headers에 남음")
    if not rows:
        problems.append("헤딩·toc 행 없음")
    if keep and not any(norm(h).startswith(norm(keep)) for h in hdrs):
        problems.append(f"진짜 머리말 `{keep}…` headers에 없음")
    if problems:
        return CheckResult("fail", f"`{text}`({_pg(page)}): " + ", ".join(problems), ev)
    lv = rows[0].get("level")
    extra = f", `{keep}…` headers 유지" if keep else ""
    return CheckResult("pass", f"`{text}` headers에서 빠지고 헤딩(level {lv}) + toc 행{extra}", ev)


def check_in_headers(refined: dict, p: dict) -> CheckResult:
    """T3: 머리말 줄이 headers로 가고 헤딩·본문 첫머리에 없음, 본문 첫 문단 유지."""
    page = p["page"]
    if not page_exists(refined, page):
        return _missing_page(page)
    hdrs = headers_on_page(refined, page)
    nh = [norm(h) for h in hdrs]
    missing = [l for l in p.get("lines", []) if not any(norm(l) == h or norm(l) in h for h in nh)]
    problems = []
    if missing:
        problems.append("headers에 없음: " + ", ".join(f"`{m}`" for m in missing))
    bad_rows = [t for t in toc_on_page(refined, page)
                if p.get("no_heading") and norm(p["no_heading"]) in _combined(t)]
    if bad_rows:
        problems.append(f"`{p['no_heading']}` toc 행 있음")
    chunks = chunks_on_page(refined, page)
    starts_hdr = [c for c in chunks if p.get("lines")
                  and norm(c.get("page_content")).startswith(norm(p["lines"][0]))]
    if starts_hdr:
        problems.append("page_content 첫머리에 머리말 줄 있음")
    body = p.get("body_starts")
    if body and not any(norm(body) in norm(c.get("page_content")) for c in chunks):
        problems.append(f"본문 첫 문단 `{body}` 없음")
    ev = [{"kind": "header", "text": h} for h in hdrs] + [_toc_ev(t) for t in bad_rows] \
        + [_chunk_ev(c) for c in starts_hdr]
    if problems:
        return CheckResult("fail", f"{_pg(page)}: " + "; ".join(problems), ev)
    return CheckResult("pass", f"{_pg(page)} headers = {hdrs}, 머리말 헤딩·toc 행 없음, 본문 첫 문단 유지", ev)


_ROW_SPLIT = re.compile(r"</tr>|\n")


def check_in_table(refined: dict, p: dict) -> CheckResult:
    """T5: 문구가 표 청크(기본: 마지막 행)에 있고 같은 쪽 text 청크에 없음."""
    page, text = p["page"], p["text"]
    last_row = p.get("last_row", True)
    if not page_exists(refined, page):
        return _missing_page(page)
    n = norm(text)
    chunks = chunks_on_page(refined, page)
    tables = [c for c in chunks if c["meta_data"].get("item_label") == "table"
              and n in norm(c.get("page_content"))]
    texts = [c for c in chunks if c["meta_data"].get("item_label") != "table"
             and n in norm(c.get("page_content"))]
    absent = p.get("absent_text")
    absent_hits = [c for c in chunks if absent and c["meta_data"].get("item_label") != "table"
                   and norm(absent) in norm(c.get("page_content"))]
    ev = [_chunk_ev(c, "table") for c in tables] + [_chunk_ev(c, "text에 남음") for c in texts] \
        + [_chunk_ev(c, "없어야 할 text") for c in absent_hits]
    if texts:
        return CheckResult("fail", f"`{text}` text 청크로 남음 ({_pg(page)})", ev)
    if absent_hits:
        return CheckResult("fail", f"`{absent}` text 청크 있음 ({_pg(page)})", ev)
    if not tables:
        return CheckResult("fail", f"`{text}` 표에도 text에도 없음 ({_pg(page)})", ev)
    t = tables[-1]
    if p.get("require_is_toc") and not t["meta_data"].get("is_toc"):
        return CheckResult("fail", f"`{text}` 표 안에 있으나 is_toc 없음", ev)
    if last_row:
        rows = [r for r in _ROW_SPLIT.split(t.get("page_content") or "") if re.search(r"\w", norm(r))]
        if not rows or n not in norm(rows[-1]):
            return CheckResult("review", f"`{text}` 표 안에 있으나 마지막 행 아님", ev)
    flags = ", item_label: table" + (", is_toc: true" if t["meta_data"].get("is_toc") else "")
    pos = "표 마지막 행" if last_row else "표 안"
    return CheckResult("pass", f"`{text}` {pos}{flags}, 별도 text 청크 없음", ev)


def check_text_remains(refined: dict, p: dict) -> CheckResult:
    """잔존 확인: 문구가 text 청크에 남아 있으면 pass(=재현)."""
    page, text = p["page"], p["text"]
    if not page_exists(refined, page):
        return _missing_page(page)
    hits = [c for c in chunks_on_page(refined, page)
            if c["meta_data"].get("item_label") == "text" and norm(text) in norm(c.get("page_content"))]
    if hits:
        return CheckResult("pass", f"`{text}` text 청크로 남음 ({_pg(page)})", [_chunk_ev(c) for c in hits])
    where = [_chunk_ev(c) for c in chunks_on_page(refined, page) if norm(text) in norm(c.get("page_content"))]
    msg = f"`{text}` text 청크에 없음" + (f" ({where[0]['label']} 청크에 있음)" if where else "")
    return CheckResult("fail", msg, where)


def check_text_absent(refined: dict, p: dict) -> CheckResult:
    """잔존 확인(누락형): 문구가 그 쪽 어디에도 없으면 pass(=재현)."""
    page, text = p["page"], p["text"]
    if not page_exists(refined, page):
        return _missing_page(page)
    hits = [c for c in chunks_on_page(refined, page) if norm(text) in norm(c.get("page_content"))]
    if hits:
        return CheckResult("fail", f"`{text}` {hits[0]['meta_data'].get('item_label')} 청크에 있음",
                           [_chunk_ev(c) for c in hits])
    return CheckResult("pass", f"`{text}` 표에도 text에도 없음 ({_pg(page)})")


_PART = re.compile(r"^part\s+\w+\b", re.I)
_CHAPTER = re.compile(r"^chapter\s+\w+\b", re.I)
_SECTION = re.compile(r"^section\s+\w+\b", re.I)
_NUM = re.compile(r"^\d+(\.\d+)*$")


def _va_expected(t: dict) -> Optional[int]:
    kind = t.get("_kind")
    if kind:
        return {"part": 1, "chapter": 2, "section": 3}[kind]
    title = (t.get("title") or "").strip()
    clause = (t.get("clause") or "").strip()
    head = f"{clause} {title}".strip() if clause and not _NUM.match(clause) else title
    if _PART.match(head) or _PART.match(title):
        return 1
    if _CHAPTER.match(head) or _CHAPTER.match(title):
        return 2
    if _SECTION.match(head) or _SECTION.match(title):
        return 3
    if clause and _NUM.match(clause):
        return 4 + clause.count(".")
    return None


def check_va_levels(refined: dict, p: dict) -> CheckResult:
    """T6: Part=1, Chapter=2, Section=3, 점 번호 조항=4+점 개수."""
    bad, checked = [], 0
    for t in _toc(refined):
        exp = _va_expected(t)
        if exp is None:
            continue
        checked += 1
        if t.get("level") != exp:
            e = _toc_ev(t)
            e["expected"] = exp
            bad.append(e)
    if checked == 0:
        return CheckResult("review", "level 규칙을 적용할 toc 행 없음")
    if bad:
        sample = ", ".join(f"`{(b['clause'] or b['title'][:20])}` {b['level']}(기대 {b['expected']})"
                           for b in bad[:5])
        return CheckResult("fail", f"level 불일치 {len(bad)}/{checked}건: {sample}", bad[:MAX_EVIDENCE])
    return CheckResult("pass", f"Part·Chapter·Section·조항 level 규칙 일치 ({checked}행)")


def check_no_level7(refined: dict, p: dict) -> CheckResult:
    deep = [t for t in _toc(refined) if (t.get("level") or 0) >= 7]
    if deep:
        return CheckResult("fail", f"level 7 이상 헤딩 {len(deep)}건 (예: `{deep[0].get('clause')}`)",
                           [_toc_ev(t) for t in deep[:MAX_EVIDENCE]])
    return CheckResult("pass", "level 7 이상 헤딩 없음")


def check_chapter_hierarchy(refined: dict, p: dict) -> CheckResult:
    """Chapter 청크의 hierarchy = 직전 Part 청크.

    Part·Chapter 헤딩이 같은 청크에 있으면(VA 표지) 청크 간 hierarchy가 없으므로
    검증할 수 없다 → 같은 청크로 세고 통과로 보지 않는다(실패도 아님).
    """
    by_id = {c["meta_data"].get("chunk_id"): c for c in _chunks(refined)}
    part_cid, checked, same, bad = None, 0, 0, []
    for t in _toc(refined):
        title = (t.get("title") or "").strip()
        kind = t.get("_kind")
        if kind == "part" or (kind is None and _PART.match(title)):
            part_cid = t.get("chunk_id")
        elif kind == "chapter" or (kind is None and _CHAPTER.match(title)):
            if part_cid is not None and t.get("chunk_id") == part_cid:
                same += 1
                continue
            checked += 1
            ch = by_id.get(t.get("chunk_id"))
            hier = ch["meta_data"].get("hierarchy") if ch else None
            if part_cid is None or hier != part_cid:
                e = _toc_ev(t)
                e["hierarchy"] = hier
                e["part_chunk_id"] = part_cid
                bad.append(e)
    if checked + same == 0:
        return CheckResult("review", "Chapter 헤딩 toc 행 없음")
    note = f", Part·Chapter 같은 청크 {same}건은 hierarchy 확인 불가" if same else ""
    if bad:
        return CheckResult("fail", f"Chapter 청크 hierarchy ≠ Part 청크 {len(bad)}/{checked}건{note}", bad)
    if checked == 0:
        return CheckResult("pass", f"Part·Chapter 같은 청크 {same}건, hierarchy 확인 불가 (별도 청크 Chapter 없음)")
    return CheckResult("pass", f"Chapter 청크 hierarchy = Part 청크 {checked}/{checked}건{note}")


def check_cover_same_chunk(refined: dict, p: dict) -> CheckResult:
    """EX-211: 표지 Part·Chapter 헤딩이 한 청크이고, 그 청크(최상위)의 hierarchy가 null."""
    by_id = {c["meta_data"].get("chunk_id"): c for c in _chunks(refined)}
    part = chapter = None
    for t in _toc(refined):
        title = (t.get("title") or "").strip()
        kind = t.get("_kind")
        if part is None and (kind == "part" or (kind is None and _PART.match(title))):
            part = t
        elif part is not None and (kind == "chapter" or (kind is None and _CHAPTER.match(title))):
            chapter = t
            break
    if part is None or chapter is None:
        return CheckResult("review", "표지 Part·Chapter 헤딩 toc 행 없음")
    ev = [_toc_ev(part), _toc_ev(chapter)]
    if part.get("chunk_id") != chapter.get("chunk_id"):
        return CheckResult("fail", f"Part·Chapter가 다른 청크 ({part.get('chunk_id')} / {chapter.get('chunk_id')})", ev)
    ch = by_id.get(part.get("chunk_id"))
    if ch is None:
        return CheckResult("review", f"표지 청크 {part.get('chunk_id')} 없음", ev)
    hier = ch["meta_data"].get("hierarchy")
    ev.append(_chunk_ev(ch))
    if hier is not None:
        return CheckResult("fail", f"Part·Chapter 한 청크지만 hierarchy = {hier} (기대 null)", ev)
    return CheckResult("pass", "Part·Chapter 한 청크, hierarchy null", ev)


def check_header_remains(refined: dict, p: dict) -> CheckResult:
    """잔존 확인: 그 쪽 headers에 문구로 시작하는 줄이 남아 있으면 pass(=재현)."""
    page, text = p.get("page"), p.get("text", "")
    if not page_exists(refined, page):
        return _missing_page(page)
    hdr = headers_on_page(refined, page)
    hit = [h for h in hdr if norm(h).startswith(norm(text))]
    if hit:
        return CheckResult("pass", f"`{text}` headers에 남음 ({_pg(page)})", [{"kind": "header", "text": h} for h in hit])
    return CheckResult("fail", f"`{text}` headers에 없음 ({_pg(page)})", [{"kind": "header", "text": h} for h in hdr])


_DOTTED = re.compile(r"^(\d+(?:\.\d+)+)\.?\s+(\S.*)$")
_TOC_LINE = re.compile(r"\.{4,}\s*\d+\s*$")


def check_untitled_dotted(refined: dict, p: dict) -> CheckResult:
    """T7: text 청크 안 점 번호 조항 줄 중 헤딩·toc 행이 없는 것 = 후보.

    VA level = 4 + 점 개수 → 점 3개 이상(level 7+)은 본문이 정상 (EX-210 알려진 제약).
    """
    page = p.get("page")
    if page is not None and not page_exists(refined, page):
        return _missing_page(page)
    toc_keys = {}
    for t in _toc(refined):
        if t.get("clause"):
            toc_keys.setdefault(norm(t["clause"]), set()).update(t.get("page_number") or [])
    cands, deep = [], set()
    for c in chunks_on_page(refined, page):
        md = c["meta_data"]
        if md.get("item_label") != "text":
            continue
        lines = (c.get("page_content") or "").splitlines()
        for i, raw in enumerate(lines):
            line = raw.strip().lstrip("#").strip()
            m = _DOTTED.match(line)
            nxt = lines[i + 1].strip() if i + 1 < len(lines) else ""
            if not m or "$" in line or _TOC_LINE.search(line):
                continue  # 수식·목차 줄(점 리더 + 쪽 번호) 제외
            if _TOC_LINE.search(nxt) and not _DOTTED.match(nxt):
                continue  # 두 줄로 나뉜 목차 줄
            clause, rest = m.group(1), m.group(2)
            if rest[0].isdigit() or len(rest.split()) < 3:
                continue  # 값·단위·번호만 있는 줄
            if 4 + clause.count(".") >= 7:
                deep.add(clause)
                continue  # 6단 초과 → 본문 (결함 아님)
            pages = set(md.get("page_number") or [])
            if norm(clause) in toc_keys and (not pages or toc_keys[norm(clause)] & pages):
                continue
            cands.append({"kind": "candidate", "clause": clause, "line": line[:160],
                          "page": md.get("page_number"), "chunk_id": md.get("chunk_id")})
    note = f" / level 7 이상 조항 {len(deep)}개는 본문 (정상)" if deep else ""
    if not cands:
        return CheckResult("pass", f"헤딩이 안 된 점 번호 조항 줄 없음 ({_pg(page)}){note}")
    sample = ", ".join(f"`{c['clause']}`" for c in cands[:5])
    return CheckResult("review", f"헤딩·toc 행 없는 점 번호 조항 후보 {len(cands)}건: {sample}{note}",
                       cands[:MAX_EVIDENCE])


_LISTNUM = re.compile(r"^(\d+\.|[a-z]\)|\((?:i|ii|iii|iv|v|vi|vii|viii|ix|x)\))$")
_LISTNUM_TITLE = re.compile(r"^(\d+\.|[a-z]\)|\((?:i|ii|iii|iv|v|vi|vii|viii|ix|x)\))\s")


def check_list_numbers_unchanged(refined: dict, p: dict) -> CheckResult:
    """T8: `1.` `a)` `(i)` 목록 번호가 헤딩이 되지 않음."""
    rows = [t for t in toc_on_page(refined, p.get("page"))
            if _LISTNUM.match((t.get("clause") or "").strip())
            or (not t.get("clause") and _LISTNUM_TITLE.match((t.get("title") or "").strip()))]
    if rows:
        return CheckResult("review", f"목록 번호 헤딩 의심 {len(rows)}건 (예: `{rows[0].get('clause')} "
                                     f"{(rows[0].get('title') or '')[:30]}`)", [_toc_ev(t) for t in rows[:MAX_EVIDENCE]])
    return CheckResult("pass", "목록 번호(`1.` `a)` `(i)`) 헤딩 없음")


def check_same_level(refined: dict, p: dict) -> CheckResult:
    page, clauses = p.get("page"), p["clauses"]
    if page is not None and not page_exists(refined, page):
        return _missing_page(page)
    rows = toc_on_page(refined, page)
    found, missing = {}, []
    for cl in clauses:
        m = _match_rows(rows, cl, None)
        if m:
            found[cl] = m[0]
        else:
            missing.append(cl)
    ev = [_toc_ev(t) for t in found.values()]
    if missing:
        return CheckResult("fail", "toc 행 없음: " + ", ".join(f"`{m}`" for m in missing), ev)
    levels = {cl: t.get("level") for cl, t in found.items()}
    desc = ", ".join(f"`{k}` {v}" for k, v in levels.items())
    if len(set(levels.values())) == 1:
        return CheckResult("pass", f"같은 level ({desc})", ev)
    return CheckResult("fail", f"level 다름 ({desc})", ev)


def check_no_fake_toc(refined: dict, p: dict) -> CheckResult:
    """T4: 지정 쪽의 가짜 toc 행(제목 빈 행, URL 행, patterns 행) 없음."""
    page = p.get("page")
    patterns = [norm(x) for x in p.get("patterns", [])]
    rows = toc_on_page(refined, page)
    fake = []
    for t in rows:
        title = (t.get("title") or "").strip()
        comb = _combined(t)
        if not title or "http" in title or ".com" in title or any(pt and pt in comb for pt in patterns):
            fake.append(t)
    if fake:
        sample = ", ".join(f"`{(t.get('title') or '(빈 제목)')[:30]}`" for t in fake[:3])
        return CheckResult("fail", f"가짜 toc 행 {len(fake)}건 ({_pg(page)}): {sample}",
                           [_toc_ev(t) for t in fake])
    if rows:
        return CheckResult("review", f"{_pg(page)} toc 행 {len(rows)}건 — 목차·속표지에서 온 행인지 확인 필요",
                           [_toc_ev(t) for t in rows[:MAX_EVIDENCE]])
    return CheckResult("pass", f"{_pg(page)} toc 행 없음")


def check_has_headers(refined: dict, p: dict) -> CheckResult:
    page = p["page"]
    if not page_exists(refined, page):
        return _missing_page(page)
    hdrs = headers_on_page(refined, page)
    rows = [t for t in toc_on_page(refined, page)
            if any(norm(h) and _combined(t).startswith(norm(h)) for h in hdrs)]
    if not hdrs:
        return CheckResult("fail", f"{_pg(page)} headers 비어 있음")
    if rows:
        return CheckResult("fail", f"머리말 문구로 된 toc 행 {len(rows)}건", [_toc_ev(t) for t in rows])
    return CheckResult("pass", f"{_pg(page)} headers 유지 ({len(hdrs)}줄)",
                       [{"kind": "header", "text": h} for h in hdrs])


def check_manual(refined: dict, p: dict) -> CheckResult:
    page = p.get("page")
    if page is None:
        return CheckResult("review", "수동 확인 필요")
    ev = [_toc_ev(t) for t in toc_on_page(refined, page)] \
        + [{"kind": "header", "text": h} for h in headers_on_page(refined, page)] \
        + [_chunk_ev(c) for c in chunks_on_page(refined, page)]
    note = p.get("note", "수동 확인 필요")
    return CheckResult("review", f"{note} ({_pg(page)} toc {len(toc_on_page(refined, page))}행)", ev[:MAX_EVIDENCE])


# ---------------------------------------------------------------- 1차: 원본 PDF 대비

MISS_MIN = 3   # 이보다 짧은 누락(쪽 번호·기호 등)은 잡음으로 보고 무시
MISS_FAIL = 8  # 원본의 연속 단어가 이만큼 통째로 없으면 Fail, 그보다 짧으면 검토 필요

_WORD = re.compile(r"[0-9A-Za-zÀ-ɏͰ-Ͽ가-힣]+")
_HYPHEN_BREAK = re.compile(r"(\w)-\s*\n\s*(\w)")
_LATEX = re.compile(r"\$\$(.+?)\$\$|\$([^$\n]+?)\$|\\\((.+?)\\\)|\\\[(.+?)\\\]", re.S)
_TEX_NAMES = {
    "alpha": "α", "beta": "β", "gamma": "γ", "delta": "δ", "epsilon": "ε", "varepsilon": "ε", "zeta": "ζ",
    "eta": "η", "theta": "θ", "vartheta": "θ", "iota": "ι", "kappa": "κ", "lambda": "λ", "mu": "μ", "nu": "ν",
    "xi": "ξ", "pi": "π", "rho": "ρ", "sigma": "σ", "tau": "τ", "upsilon": "υ", "phi": "φ", "varphi": "φ",
    "chi": "χ", "psi": "ψ", "omega": "ω", "Gamma": "Γ", "Delta": "Δ", "Theta": "Θ", "Lambda": "Λ", "Xi": "Ξ",
    "Pi": "Π", "Sigma": "Σ", "Phi": "Φ", "Psi": "Ψ", "Omega": "Ω",
    "times": "×", "cdot": "·", "le": "≤", "leq": "≤", "ge": "≥", "geq": "≥", "pm": "±", "circ": "°",
    "degree": "°", "infty": "∞", "approx": "≈", "neq": "≠", "%": "%",
}
_MATH_WORDS = {"min", "max", "sin", "cos", "tan", "log", "exp", "lim", "sup", "inf", "det", "mod", "arg", "sqrt"}


def _plain(s: Optional[str]) -> str:
    s = unicodedata.normalize("NFKC", html.unescape(_TAG.sub(" ", s or "")))
    s = s.replace("­", "")
    return _HYPHEN_BREAK.sub(r"\1\2", s)


def _delatex(s: str) -> str:
    s = re.sub(r"\\([A-Za-z]+)", lambda m: " " + _TEX_NAMES.get(m.group(1), "") + " "
               if m.group(1) in _TEX_NAMES else " ", s)
    s = re.sub(r"\\[,;:! ]", " ", s)
    return re.sub(r"[\^_{}~$]", "", s)


def _words(s: str) -> List[str]:
    return _WORD.findall(s)


def _joined(s: str) -> str:
    return "".join(_words(s)).lower()


def _pdf_pages(refined: dict):
    """(pages, 문제 메시지). pages = {쪽: 텍스트}."""
    pages = refined.get("_pdf_pages")
    if pages is None:
        return None, "원본 PDF 텍스트 없음 — 이 기능 이전 실행입니다. PDF를 다시 올려 실행하세요"
    if "_error" in pages:
        return None, pages["_error"]
    if sum(len(_words(t)) for t in pages.values()) < 5:
        return None, "원본 PDF에서 글자를 거의 뽑지 못함(스캔본일 수 있음) — 사람이 확인"
    return pages, ""


def _parsed_page_text(refined: dict, page: int) -> str:
    parts = []
    for c in _chunks(refined):
        md = c["meta_data"]
        if page in [int(x) for x in (md.get("page_number") or [])]:
            parts.append(_delatex(_plain(c.get("page_content"))))
            for pm in md.get("page_meta") or []:
                if pm.get("page_number") == page:
                    parts += [_plain(h) for h in (pm.get("headers") or []) + (pm.get("footers") or [])]
    return "\n".join(parts)


RESCUE_MIN = 6  # 순서가 어긋난 구간 중 이만큼 연속으로 다른 곳에 그대로 있으면 순서만 바뀐 것으로 본다


def _missing_segments(src: str, parsed: str):
    """원본 단어 중 파싱 결과에 없는 연속 구간. (구간 단어 목록들, 원본 단어 수, 일치 단어 수)

    1) 원본·파싱 단어를 순서대로 맞춘다(difflib).
    2) 맞지 않은 구간은 통째로, 또는 RESCUE_MIN 단어 이상 이어진 부분이 파싱 결과 어딘가에 그대로 있으면
       순서만 바뀐 것으로 보고 뺀다(표·머리말 위치 이동, 낱말 나눔 차이).
    """
    pw = _words(_plain(src))
    low = [w.lower() for w in pw]
    jw = [w.lower() for w in _words(parsed)]
    n = len(low)
    cov = [False] * n
    for b in difflib.SequenceMatcher(None, low, jw, autojunk=False).get_matching_blocks():
        for k in range(b.a, b.a + b.size):
            cov[k] = True
    pj = "".join(jw)

    def found(a: int, b: int) -> bool:
        return "".join(low[a:b]) in pj

    i = 0
    while i < n:
        if cov[i]:
            i += 1
            continue
        j = i
        while j < n and not cov[j]:
            j += 1
        if found(i, j):
            cov[i:j] = [True] * (j - i)
        else:
            a = i
            while a < j:
                lo, hi = a, j  # found(a, k)는 k가 커질수록 거짓이 되는 쪽 → 가장 긴 k를 이분 탐색
                while lo < hi:
                    mid = (lo + hi + 1) // 2
                    if found(a, mid):
                        lo = mid
                    else:
                        hi = mid - 1
                if lo - a >= RESCUE_MIN:
                    cov[a:lo] = [True] * (lo - a)
                    a = lo
                else:
                    a += 1
        i = j
    segs, i = [], 0
    while i < n:
        if cov[i]:
            i += 1
            continue
        j = i
        while j < n and not cov[j]:
            j += 1
        segs.append(pw[i:j])
        i = j
    return segs, n, sum(cov)


def check_pdf_missing(refined: dict, p: dict) -> CheckResult:
    """1차: 원본 PDF 쪽 글자가 page_content(+headers·footers)에 빠짐없이 있는지."""
    pages, problem = _pdf_pages(refined)
    if pages is None:
        return CheckResult("review", problem)
    lo, hi = int(p.get("min_words", MISS_MIN)), int(p.get("fail_words", MISS_FAIL))
    found, total, ok = [], 0, 0
    for page in sorted(pages):
        segs, n, c = _missing_segments(pages[page], _parsed_page_text(refined, page))
        total += n
        ok += c
        found += [{"kind": "missing", "page": page, "words": len(s), "text": " ".join(s)[:200]}
                  for s in segs if len(s) >= lo]
    rate = f"원본 {total}단어 중 {100 * ok / max(1, total):.1f}% 일치, {len(pages)}쪽"
    if not found:
        return CheckResult("pass", f"누락 없음 ({rate})")
    big = [f for f in found if f["words"] >= hi]
    found.sort(key=lambda f: -f["words"])
    sample = "; ".join(f"{f['page']}쪽 `{f['text'][:60]}`" for f in found[:3])
    msg = f"누락 후보 {len(found)}건(연속 {hi}단어 이상 {len(big)}건): {sample} ({rate})"
    return CheckResult("fail" if big else "review", msg, found[:MAX_EVIDENCE])


def check_latex_misread(refined: dict, p: dict) -> CheckResult:
    """1차: page_content의 LaTeX가 원본 글자와 맞는지. 일반 글자가 수식이 됐거나 원본에 없는 수식 = 후보."""
    pages, problem = _pdf_pages(refined)
    all_src = _joined(_plain("\n".join(pages.values()))) if pages else ""
    spans, cands = 0, []
    for c in _chunks(refined):
        md = c["meta_data"]
        cpages = [int(x) for x in (md.get("page_number") or [])]
        src = _joined(_plain("\n".join(pages.get(x, "") for x in cpages))) if pages else ""
        src = src or all_src
        for m in _LATEX.finditer(c.get("page_content") or ""):
            spans += 1
            inner = next(g for g in m.groups() if g is not None)
            plain = _delatex(inner)
            ev = {"kind": "latex", "page": cpages[0] if cpages else None, "chunk_id": md.get("chunk_id"),
                  "latex": m.group(0)[:160]}
            words = [w for w in re.findall(r"[A-Za-z]{3,}", plain) if w.lower() not in _MATH_WORDS]
            if len(words) >= 2:
                cands.append(dict(ev, reason="일반 글자가 수식으로"))
            elif pages and _joined(plain) and _joined(plain) not in src:
                cands.append(dict(ev, reason="원본에 없음"))
    if spans == 0:
        return CheckResult("pass", "LaTeX 없음")
    tail = "" if pages else f" — {problem}"
    if not cands:
        if not pages:
            return CheckResult("review", f"LaTeX {spans}개, 원본과 비교 못 함{tail}")
        return CheckResult("pass", f"LaTeX {spans}개, 오인식 후보 없음")
    kinds = Counter(c["reason"] for c in cands)
    sample = "; ".join(f"{c['page']}쪽 `{c['latex'][:50]}`" for c in cands[:3])
    return CheckResult("review", f"LaTeX {spans}개 중 오인식 후보 {len(cands)}건 ("
                       + ", ".join(f"{k} {v}" for k, v in kinds.items()) + f"): {sample}{tail}", cands[:MAX_EVIDENCE])


CHECKS: Dict[str, Callable[[dict, dict], CheckResult]] = {
    "heading": check_heading,
    "not_in_headers": check_not_in_headers,
    "in_headers": check_in_headers,
    "in_table": check_in_table,
    "text_remains": check_text_remains,
    "text_absent": check_text_absent,
    "va_levels": check_va_levels,
    "no_level7": check_no_level7,
    "chapter_hierarchy": check_chapter_hierarchy,
    "cover_same_chunk": check_cover_same_chunk,
    "header_remains": check_header_remains,
    "pdf_missing": check_pdf_missing,
    "latex_misread": check_latex_misread,
    "untitled_dotted": check_untitled_dotted,
    "list_numbers_unchanged": check_list_numbers_unchanged,
    "same_level": check_same_level,
    "no_fake_toc": check_no_fake_toc,
    "has_headers": check_has_headers,
    "manual": check_manual,
}
