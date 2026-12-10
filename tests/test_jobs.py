import json

from kcqa.jobs import start_run
from kcqa.parser_client import ParserError
from kcqa.rounds.v1_0_0_2 import match_doc

from .conftest import BASE

GOOD = "VA-RULES_Pt3_Ch10_sample.pdf"


class FakeClient:
    def __init__(self, fail_names=()):
        self.fail_names = set(fail_names)
        self.uploaded = []

    def upload(self, path):
        self.uploaded.append(path.name)
        return f"id-{len(self.uploaded)}"

    def wait(self, doc_id, on_progress=None):
        idx = int(doc_id.split("-")[1]) - 1
        if self.uploaded[idx] in self.fail_names:
            raise ParserError("파싱 FAILED: boom")
        if on_progress:
            on_progress({"status": "PROCESSING", "progress": 50})
        return {"status": "SUCCESS", "progress": 100}

    def get_json(self, doc_id):
        return json.loads(json.dumps(BASE))

    def get_md(self, doc_id):
        return "# md"


OPT = {"round": "v1_0_0_2", "tickets": ["EX-211"]}


def test_job_happy_path(tmp_path):
    run = start_run([(GOOD, b"%PDF")], FakeClient(), tmp_path, option=OPT, match_doc=match_doc, background=False)
    item = run.items[0]
    assert item.state == "완료", item.error
    assert item.doc_key == "VA_Pt3_Ch10"
    folder = run.dir / item.folder
    assert (folder / "refined.json").exists() and (folder / "refined.md").exists()
    assert not (folder / "source.pdf").exists()  # 원본 PDF는 남기지 않는다
    assert run.done and run.sheets == []


def test_job_parser_failure_isolated(tmp_path):
    bad = "VB-RULES_PartB_2025-07_x.pdf"
    run = start_run([(bad, b"1"), (GOOD, b"2")], FakeClient(fail_names=[bad]), tmp_path, background=False)
    by = {i.filename: i for i in run.items}
    assert by[bad].state == "실패" and "FAILED" in by[bad].error
    assert by[GOOD].state == "완료"
    assert run.done
    for it in run.items:
        assert not (run.dir / it.folder / "source.pdf").exists()


def test_duplicate_upload_names(tmp_path):
    run = start_run([(GOOD, b"1"), (GOOD, b"2")], FakeClient(), tmp_path, background=False)
    assert sorted(i.folder for i in run.items) == [GOOD[:-4], GOOD[:-4] + "_2"]


def test_unmatched_file(tmp_path):
    run = start_run([("random.pdf", b"1")], FakeClient(), tmp_path, background=False)
    item = run.items[0]
    assert item.state == "완료" and item.doc_key is None
    assert (run.dir / item.folder / "refined.json").exists()


def test_upload_named_source_pdf(tmp_path):
    client = FakeClient()
    run = start_run([("source.pdf", b"%PDF-src")], client, tmp_path, background=False)
    item = run.items[0]
    assert item.state == "완료", item.error
    assert client.uploaded == ["source.pdf"]
    assert not (run.dir / item.folder / "source.pdf").exists()


def test_document_id_saved_even_when_parse_fails(tmp_path):
    # 시간 초과·실패해도 나중에 결과를 받아올 수 있게 parser 문서 ID를 남긴다
    bad = "VB-RULES_PartB_2025-07_x.pdf"
    run = start_run([(bad, b"1")], FakeClient(fail_names=[bad]), tmp_path, background=False)
    folder = run.dir / run.items[0].folder
    assert (folder / "document_id.txt").read_text().strip() == "id-1"


def test_folder_names_never_collide():
    from kcqa.jobs import _folders
    f = _folders(["A.pdf", "A.pdf", "A_2.pdf", "abc.pdf", "ABC.pdf"])
    assert len({x.lower() for x in f}) == 5
    assert f[:2] == ["A", "A_2"]


def test_job_saves_source_pages_not_pdf(tmp_path):
    from kcqa.pdftext import load_pages

    from .pdfmake import make_pdf
    run = start_run([(GOOD, make_pdf(["First page words", "Second page"]))], FakeClient(), tmp_path, background=False)
    folder = run.dir / run.items[0].folder
    assert {k: v.strip() for k, v in load_pages(folder).items()} == {1: "First page words", 2: "Second page"}
    assert not list(folder.glob("*.pdf"))


def test_job_bad_pdf_text_does_not_fail_run(tmp_path):
    from kcqa.pdftext import load_pages
    run = start_run([(GOOD, b"%PDF")], FakeClient(), tmp_path, background=False)
    assert run.items[0].state == "완료"
    assert "_error" in load_pages(run.dir / run.items[0].folder)
