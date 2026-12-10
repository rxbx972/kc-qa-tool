import io
import json
import zipfile
from datetime import datetime

import openpyxl
import pytest
from fastapi.testclient import TestClient

from kcqa import app as appmod
from kcqa.app import create_app
from kcqa.jobs import Item, Run
from kcqa.users import UserStore

from .test_jobs import GOOD, FakeClient

PW = "pw-12345678"
OPT = json.dumps({"round": "v1_0_0_2", "tickets": ["EX-211", "EX-210"]})
PDF = "application/pdf"


class KeyClient(FakeClient):
    api_key = "SECRET-KEY-123"


@pytest.fixture
def env(tmp_path):
    users = tmp_path / "users.json"
    UserStore(users).add("alice", PW)
    UserStore(users).add("bob", PW)
    return tmp_path, users


def _app(env, **kw):
    out, users = env
    return create_app(out_root=out / "output", users_path=users, client=KeyClient(), sync=True,
                      secret="test-secret", **kw)


def _login(c, name="alice"):
    assert c.post("/api/login", json={"username": name, "password": PW}).status_code == 200
    return c


@pytest.fixture
def app(env):
    return _app(env)


@pytest.fixture
def client(app):
    with TestClient(app) as c:
        yield _login(c)


def _upload(c, names=(GOOD,), option=None):
    data = {"option": option} if option else {}
    return c.post("/api/runs", files=[("files", (n, b"%PDF", PDF)) for n in names], data=data)


def test_app_client_waits_three_hours():
    assert appmod.PARSE_TIMEOUT == 3 * 3600


def test_requires_login(app):
    with TestClient(app) as anon:
        assert anon.get("/api/runs").status_code == 401
        assert anon.get("/", follow_redirects=False).status_code == 303


def test_no_option_run(client):
    r = _upload(client)
    assert r.status_code == 200, r.text
    rid = r.json()["run_id"]
    d = client.get(f"/api/runs/{rid}").json()
    assert d["done"] and d["items"][0]["state"] == "완료" and d["sheets"] == [] and d["user"] == "alice"
    z = client.get(f"/api/runs/{rid}/outputs.zip")
    assert z.status_code == 200
    folder = d["items"][0]["folder"]
    assert set(zipfile.ZipFile(io.BytesIO(z.content)).namelist()) == {f"{folder}/refined.json", f"{folder}/refined.md"}
    assert client.get(f"/api/runs/{rid}/files/{folder}/refined.md").text == "# md"
    assert d["items"][0]["scope"] is None  # 검증 옵션 끔
    assert _upload(client, ["a.txt"]).status_code == 400


def test_option_run_makes_sheet(client):
    rid = _upload(client, option=OPT).json()["run_id"]
    d = client.get(f"/api/runs/{rid}").json()
    assert len(d["sheets"]) == 1 and d["items"][0]["counts"]
    r = client.get(f"/api/runs/{rid}/sheets/{d['sheets'][0]['name']}")
    assert r.status_code == 200
    assert openpyxl.load_workbook(io.BytesIO(r.content)).sheetnames == ["요약", "검증 옵션", "8_EX-210", "9_EX-211"]
    row = next(x for x in client.get("/api/runs").json() if x["id"] == rid)
    assert row["option_label"] == "v1.0.0 2차 · 2개" and row["state_label"] == "완료"
    assert row["filenames"] == [it["filename"] for it in d["items"]]
    assert row["option"]["tickets"] == ["EX-210", "EX-211"]
    ts = d["items"][0]["scope"]["tickets"]
    assert [t["id"] for t in ts] == ["EX-210", "EX-211"]
    assert all(t["counts"] for t in ts)  # 티켓별 판정 개수


def test_option_run_rejects_non_golden(client, env):
    r = _upload(client, [GOOD, "random.pdf"], option=OPT)
    assert r.status_code == 400 and "골든셋이 아닌 파일: random.pdf" in r.json()["detail"]
    assert not list((env[0] / "output" / "runs").glob("*/run.json"))


def test_plan_endpoint(client):
    r = client.post("/api/rounds/v1_0_0_2/plan", json={"filenames": [GOOD], "tickets": ["EX-201"]})
    assert r.status_code == 200
    assert r.json()["applicable"] == ["EX-210", "EX-211"] and r.json()["errors"]
    assert client.post("/api/rounds/nope/plan", json={"filenames": [], "tickets": []}).status_code == 404
    rounds = client.get("/api/rounds").json()
    assert rounds[0]["id"] == "v1_0_0_2" and rounds[0]["tickets"][-1]["id"] == "EX-205"
    assert rounds[0]["tickets"][-1]["scope"] == "목차 청크 중복 출력" and rounds[0]["tickets"][-1]["label"] == "EX-205"


def test_runs_list_visible_to_all(app):
    with TestClient(app) as m:
        _upload(_login(m, "bob"))
    with TestClient(app) as j:
        runs = _login(j).get("/api/runs").json()
    assert [r["user"] for r in runs] == ["bob"]


def test_reanalyze_adds_sheet(client):
    rid = _upload(client).json()["run_id"]
    assert next(r for r in client.get("/api/runs").json() if r["id"] == rid)["can_reanalyze"]
    r = client.post(f"/api/runs/{rid}/reanalyze", json={"round": "v1_0_0_2", "tickets": ["EX-211"]})
    assert r.status_code == 200, r.text
    row = next(x for x in client.get("/api/runs").json() if x["id"] == rid)
    assert row["option_label"] == "v1.0.0 2차 · 1개" and len(row["sheets"]) == 1
    bad = client.post(f"/api/runs/{rid}/reanalyze", json={"round": "v1_0_0_2", "tickets": ["EX-201"]})
    assert bad.status_code == 400


def test_reanalyze_requires_done(client, app):
    store = app.state.store
    run = Run("r-busy", store.root / "r-busy", [Item(GOOD, "x", state="파싱중")], user="u",
              created_at=datetime.now().isoformat())
    run.dir.mkdir(parents=True)
    store.add(run)
    r = client.post("/api/runs/r-busy/reanalyze", json={"round": "v1_0_0_2", "tickets": ["EX-211"]})
    assert r.status_code == 409


def test_download_rejects_unknown_names(client):
    rid = _upload(client, option=OPT).json()["run_id"]
    folder = client.get(f"/api/runs/{rid}").json()["items"][0]["folder"]
    for path in ["sheets/run.json", "sheets/..%2Frun.json", f"files/{folder}/status.json",
                 f"files/{folder}/source.pdf", "files/..%2F..%2Fusers.json/refined.json"]:
        assert client.get(f"/api/runs/{rid}/{path}").status_code == 404, path
    assert client.get("/api/runs/nope/outputs.zip").status_code == 404


def test_restore_on_startup(env):
    with TestClient(_app(env)) as c:
        rid = _upload(_login(c)).json()["run_id"]
    with TestClient(_app(env)) as c2:
        assert [r["id"] for r in _login(c2).get("/api/runs").json()] == [rid]


def test_ledger_download(client):
    assert client.get("/api/ledger/v1_0_0_2.xlsx").status_code == 404
    _upload(client, option=OPT)
    r = client.get("/api/ledger/v1_0_0_2.xlsx")
    assert r.status_code == 200 and "KC_v1.0.0_2" in r.headers["content-disposition"]


def test_no_api_key_in_responses(client):
    rid = _upload(client, option=OPT).json()["run_id"]
    d = client.get(f"/api/runs/{rid}").json()
    bodies = [client.get(u).content for u in
              ["/api/runs", f"/api/runs/{rid}", f"/api/runs/{rid}/outputs.zip",
               f"/api/runs/{rid}/sheets/{d['sheets'][0]['name']}", "/api/rounds", "/api/ledger/v1_0_0_2.xlsx"]]
    assert all(b"SECRET-KEY-123" not in b for b in bodies)


def test_index_has_spec_copy(client):
    html = client.get("/").text
    for s in ["KC 파싱 품질 검증 도구", "검증 옵션 사용",
              "파싱 산출물(refined.json, refined.md)만 받습니다.",
              "고른 티켓으로 판정한 <b>분석 시트(xlsx)</b>를 받습니다.",
              "골든셋 파일명을 바꾸지 말고 그대로 올리세요", "올린 파일에 해당 문서가 없는 티켓",
              "올린 파일과 관계없는 티켓", "골든셋이 아닌 파일", "실행 ID", "검증 범위 별 판정 결과",
              "다시 분석", "재파싱 없음",
              "→ 같은 실행에 새 시트가 추가됩니다. 이전 시트는 [시트 ▾]에서 계속 받을 수 있습니다.",
              "누적 시트", "산출물 zip", "전체 선택", "로그아웃"]:
        assert s in html, s


def test_ledger_status(client):
    st = client.get("/api/ledger").json()
    assert [x["round"] for x in st] == ["v1_0_0_2", "v1_0_0_1"]  # 최신 차수 먼저
    assert st[0]["docs"] == 0 and st[0]["docs_total"] == 12 and st[0]["updated_at"] is None
    assert st[0]["name"] == "v1.0.0 2차" and st[0]["revised"]
    _upload(client, option=OPT)
    st = client.get("/api/ledger").json()
    assert st[0]["docs"] == 1 and st[0]["updated_at"]


def test_both_rounds_kept_after_reanalysis_with_other_round(client):
    rid = _upload(client, option=OPT).json()["run_id"]  # 2차로 분석
    r = client.post(f"/api/runs/{rid}/reanalyze", json={"round": "v1_0_0_1", "tickets": ["데이터 누락", "LaTeX"]})
    assert r.status_code == 200, r.text
    row = next(x for x in client.get("/api/runs").json() if x["id"] == rid)
    assert [a["round"] for a in row["analyses"]] == ["v1_0_0_2", "v1_0_0_1"]
    assert row["sheet_rounds"] == ["v1_0_0_2", "v1_0_0_1"]
    d2 = client.get(f"/api/runs/{rid}?round=v1_0_0_2").json()
    assert [t["id"] for t in d2["items"][0]["scope"]["tickets"]] == ["EX-210", "EX-211"] and d2["items"][0]["counts"]
    d1 = client.get(f"/api/runs/{rid}?round=v1_0_0_1").json()
    assert [t["label"] for t in d1["items"][0]["scope"]["tickets"]] == ["티켓 없음", "EX-101, EX-102"]
    assert client.get(f"/api/runs/{rid}?round=nope").json()["items"][0]["scope"] is None
