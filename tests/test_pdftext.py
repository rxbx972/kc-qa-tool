from kcqa.pdftext import SOURCE_FILE, extract_pages, load_pages, save_pages

from .pdfmake import make_pdf


def test_extract_pages(tmp_path):
    p = tmp_path / "a.pdf"
    p.write_bytes(make_pdf(["Hello world page one", ["Second page", "has two lines"]]))
    pages = extract_pages(p)
    assert [x["page"] for x in pages] == [1, 2]
    assert "Hello world page one" in pages[0]["text"]
    assert "has two lines" in pages[1]["text"]


def test_save_load_roundtrip(tmp_path):
    save_pages(tmp_path, [{"page": 1, "text": "a b"}, {"page": 2, "text": "c"}])
    assert (tmp_path / SOURCE_FILE).exists()
    assert load_pages(tmp_path) == {1: "a b", 2: "c"}


def test_load_missing_and_error(tmp_path):
    assert load_pages(tmp_path) is None
    save_pages(tmp_path, None, error="boom")
    assert load_pages(tmp_path) == {"_error": "boom"}


def test_extract_bad_pdf_raises(tmp_path):
    p = tmp_path / "bad.pdf"
    p.write_bytes(b"not a pdf")
    try:
        extract_pages(p)
    except Exception:
        return
    assert False, "should raise"
