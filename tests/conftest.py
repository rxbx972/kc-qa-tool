import copy

import pytest


def chunk(cid, pages, label, content, headers=None, hierarchy=None, is_toc=None, printed=None):
    md = {
        "chunk_id": cid,
        "item_label": label,
        "page_number": pages,
        "hierarchy": hierarchy,
        "page_meta": [
            {"page_number": p, "printed_page_number": (printed or {}).get(p),
             "headers": (headers or {}).get(p, []), "footers": []}
            for p in pages
        ],
    }
    if is_toc is not None:
        md["is_toc"] = is_toc
    return {"page_content": content, "meta_data": md}


def toc(level, clause, title, pages, cid, part=None, chapter=None, section=None):
    return {"level": level, "clause": clause, "title": title, "page_number": pages,
            "printed_page_number": [str(p) for p in pages], "chunk_id": cid,
            "part": part, "chapter": chapter, "section": section}


BASE = {
    "documents": [
        chunk("c-part", [1], "text", "# Part 3 Structure"),
        chunk("c-ch", [1], "text", "## Chapter 10 Additional rules", hierarchy="c-part"),
        chunk("c-toc", [3], "table",
              "| 1 General | 10 |\n| 1.1 Introduction ........ 48 |", is_toc=True),
        chunk("c-sec", [5], "text", "### Section 2 Loads", hierarchy="c-ch"),
        chunk("c-2", [5], "text", "#### 2 Bottom impact load\nThe pressure ...", hierarchy="c-sec"),
        chunk("c-21", [5], "text", "##### 2.1 Design bottom impact load\nText.", hierarchy="c-2"),
        chunk("c-39", [39], "text", "#### 2.3.3 Longitudinal strength\nBody text.",
              headers={39: ["Pt X, Ch 1, Sec 10"]}),
        chunk("c-40", [40], "text",
              "2.2.4 The layout of the wires shall be such that they are protected\n"
              "a) first item\n2.5 m\n$2.1 x$"),
        chunk("c-29", [29], "text", "the unit has been tested at the factory",
              headers={29: ["Part 4 Systems and Equipment", "Chapter 6 Pipe Systems",
                            "Section 2 Metal Pipes", "4-6-2"]}),
    ],
    "metadata": {
        "toc_entries": [
            toc(1, None, "Part 3 Structure", [1], "c-part"),
            toc(2, None, "Chapter 10 Additional rules", [1], "c-ch"),
            toc(3, None, "Section 2 Loads", [5], "c-sec"),
            toc(4, "2", "Bottom impact load", [5], "c-2"),
            toc(5, "2.1", "Design bottom impact load", [5], "c-21"),
            toc(6, "2.3.3", "Longitudinal strength", [39], "c-39"),
        ]
    },
}


@pytest.fixture
def refined():
    return copy.deepcopy(BASE)
