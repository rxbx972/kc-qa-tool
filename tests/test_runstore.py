import json
import threading
import time
from datetime import datetime, timedelta

from kcqa.jobs import Item, Run, start_run
from kcqa.rounds.v1_0_0_2 import match_doc
from kcqa.runstore import RESTART_ERROR, RunStore

from .test_jobs import GOOD, FakeClient

OPT = {"round": "v1_0_0_2", "tickets": ["EX-211"]}


def test_source_pdf_deleted_after_parse(tmp_path):
    bad = "VB-RULES_PartB_2025-07_x.pdf"
    run = start_run([(GOOD, b"1"), (bad, b"2")], FakeClient(fail_names=[bad]), tmp_path, background=False)
    assert not list(tmp_path.rglob("*.pdf"))
    assert (run.dir / run.items[0].folder / "refined.json").exists()


def test_run_json_written_and_restored(tmp_path):
    store = RunStore(tmp_path)
    run = start_run([(GOOD, b"%PDF")], FakeClient(), tmp_path, user="alice", option=OPT, match_doc=match_doc,
                    background=False, on_saved=store.save)
    assert json.loads((run.dir / "run.json").read_text(encoding="utf-8"))["done"] is True
    s2 = RunStore(tmp_path)
    assert s2.restore() == 1
    r = s2.get(run.id)
    assert r.user == "alice" and r.done and r.option == OPT
    assert r.items[0].state == "완료" and r.items[0].doc_key == "VA_Pt3_Ch10"


def _put(store, rid, created, option=None, done=True, state="완료"):
    run = Run(rid, store.root / rid, [Item("a.pdf", "a", state=state)], user="u",
              created_at=created.isoformat(timespec="seconds"), option=option, done=done)
    run.dir.mkdir(parents=True)
    store.add(run)
    store.save(run)
    return run


def test_restore_marks_unfinished_failed(tmp_path):
    _put(RunStore(tmp_path), "r1", datetime.now(), done=False, state="파싱중")
    s = RunStore(tmp_path)
    s.restore()
    r = s.get("r1")
    assert r.done and r.items[0].state == "실패" and r.items[0].error == RESTART_ERROR
    assert json.loads((r.dir / "run.json").read_text(encoding="utf-8"))["items"][0]["state"] == "실패"


def test_cleanup_keeps_option_and_unfinished(tmp_path):
    s = RunStore(tmp_path)
    now = datetime(2026, 12, 20, 12, 0)
    old, young = now - timedelta(days=8), now - timedelta(days=6)
    _put(s, "old-plain", old)
    _put(s, "old-option", old, option=OPT)
    _put(s, "old-running", old, done=False, state="파싱중")
    _put(s, "young-plain", young)
    assert s.cleanup(now) == ["old-plain"]
    assert not (tmp_path / "old-plain").exists()
    assert {r.id for r in s.list()} == {"old-option", "old-running", "young-plain"}


class SlowClient(FakeClient):
    def __init__(self):
        super().__init__()
        self.now = 0
        self.max = 0
        self.lock = threading.Lock()

    def upload(self, path):
        with self.lock:
            self.now += 1
            self.max = max(self.max, self.now)
            return super().upload(path)

    def wait(self, doc_id, on_progress=None):
        time.sleep(0.05)
        try:
            return super().wait(doc_id, on_progress)
        finally:
            with self.lock:
                self.now -= 1


def test_global_kc_limit_three(tmp_path):
    c = SlowClient()
    runs = [start_run([(f"f{i}_{j}.pdf", b"x") for j in range(4)], c, tmp_path, background=True) for i in range(2)]
    t0 = time.time()
    while not all(r.done for r in runs) and time.time() - t0 < 10:
        time.sleep(0.02)
    assert all(r.done for r in runs)
    assert c.max == 3


def test_no_option_run_has_no_doc_key(tmp_path):
    run = start_run([(GOOD, b"x")], FakeClient(), tmp_path, match_doc=match_doc, background=False)
    assert run.items[0].doc_key is None and run.sheets == []
