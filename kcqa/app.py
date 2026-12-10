"""KC 파싱 품질 검증 도구 팀 서버.  실행: ./run.sh  →  http://<Mac IP>:8000

흐름: PDF 업로드 → KC API 파싱 → 산출물 다운로드.
검증 옵션(QA 차수 + 티켓)을 켜면 판정 분석 시트(xlsx)도 만든다.
"""
from __future__ import annotations

import json
import os
import secrets
import shutil
import tempfile
import threading
import zipfile
from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path
from typing import Callable, List, Optional

from dotenv import dotenv_values
from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel
from starlette.background import BackgroundTask

from .analysis import has_outputs, run_analysis
from .auth import LoginGuard, current_user, install_auth
from .jobs import TERMINAL_STATES, Run, start_run
from .ledger import Ledger, ledger_path
from .options import plan_option
from .parser_client import ParserClient, load_settings
from .rounds import load_rounds
from .runstore import RunStore
from .users import UserStore

PARSE_TIMEOUT = 3 * 3600  # 파싱 대기 한도(초). VB는 1시간을 넘기기도 함
CLEANUP_EVERY = 3600  # 옵션 없는 실행 정리 주기(초)
OUTPUT_FILES = ("refined.json", "refined.md")

ROOT = Path(__file__).resolve().parent.parent
STATIC = ROOT / "static"


class PlanBody(BaseModel):
    filenames: List[str] = []
    tickets: List[str] = []


class ReanalyzeBody(BaseModel):
    round: str
    tickets: List[str] = []


def _secret() -> Optional[str]:
    return os.environ.get("SESSION_SECRET") or dotenv_values(ROOT / ".env").get("SESSION_SECRET") or None


def _option_label(run: Run, rounds) -> str:
    if not run.option:
        return "—"
    rnd = rounds.get(run.option.get("round"))
    if not rnd:
        return run.option.get("round") or "—"
    n = len(run.option.get("tickets") or [])
    return f"{rnd.name} · {'전체' if n == len(rnd.tickets) else f'{n}개'}"


def _analyses(run: Run) -> List[dict]:
    """차수별 마지막 분석 옵션. 1차로 돌린 뒤 2차로 다시 분석해도 두 차수 모두 남는다."""
    by = {}
    for s in run.sheets:
        if s.get("round"):
            by.pop(s["round"], None)
            by[s["round"]] = {"round": s["round"], "tickets": s.get("tickets") or []}
    if run.option and run.option.get("round") not in by:  # 파싱 중이라 아직 시트가 없는 실행
        by[run.option["round"]] = {"round": run.option["round"], "tickets": run.option.get("tickets") or []}
    return list(by.values())


def _pick_analysis(run: Run, round_id: Optional[str]) -> Optional[dict]:
    """round_id 차수의 마지막 분석 옵션. 없으면 실행의 마지막 분석."""
    an = _analyses(run)
    if round_id:
        return next((a for a in an if a["round"] == round_id), None)
    return an[-1] if an else None


def _item_counts(run: Run, it, a: Optional[dict]) -> dict:
    if not a:
        return {}
    if a["round"] in it.counts_by_round:
        return it.counts_by_round[a["round"]]
    # 차수별 개수를 따로 저장하기 전의 실행: 마지막 분석 차수만 안다
    return it.counts if (run.option or {}).get("round") == a["round"] else {}


def _item_scope(a: Optional[dict], filename: str, rounds, by_ticket: Optional[dict] = None) -> Optional[dict]:
    """파일별 검증 범위와 범위(티켓)별 판정 개수. 검증 옵션을 껐으면 None.

    counts가 None이면 티켓별 개수를 저장하기 전의 분석이라 모른다는 뜻."""
    rnd = rounds.get((a or {}).get("round"))
    if not rnd:
        return None
    doc = rnd.match_doc(filename)
    if not doc:
        return {"doc_key": None, "tickets": []}
    sel = set(a.get("tickets") or [])
    have = set(rnd.tickets_for_doc(doc.key))
    return {"doc_key": doc.key, "tickets": [
        {"id": t.id, "label": t.label, "scope": t.scope, "desc": t.desc,
         "counts": by_ticket.get(t.id, {}) if by_ticket is not None else None}
        for t in rnd.tickets if t.id in sel and t.id in have]}


def _state_label(run: Run) -> str:
    if run.analyzing:
        return "분석중"
    if run.done:
        failed = sum(1 for it in run.items if it.state == "실패")
        return f"완료(실패 {failed})" if failed else "완료"
    active = [it for it in run.items if it.state not in TERMINAL_STATES]
    if any(it.state == "파싱중" for it in active):
        p = sum(it.progress for it in active if it.state == "파싱중") // max(1, sum(1 for it in active if it.state == "파싱중"))
        return f"파싱중 {p}%"
    if any(it.state == "업로드" for it in active):
        return "업로드"
    return "대기" if active else "분석중"


def create_app(out_root: Path = ROOT / "output", users_path: Path = ROOT / "users.json", client=None,
               sync: bool = False, secret: Optional[str] = None,
               now: Callable[[], datetime] = datetime.now) -> FastAPI:
    out_root = Path(out_root)
    rounds = load_rounds()
    store = RunStore(out_root / "runs")
    stop = threading.Event()

    def get_client():
        if app.state.client is None:
            s = load_settings()  # KC_API_KEY 없으면 여기서 명확한 오류
            app.state.client = ParserClient(s.base_url, s.api_key, timeout=PARSE_TIMEOUT)
        return app.state.client

    def cleanup():
        gone = store.cleanup(now())
        if gone:
            print(f"[kc-qa] 7일 지난 옵션 없는 실행 {len(gone)}개 삭제")

    def cleanup_loop():
        while not stop.wait(CLEANUP_EVERY):
            try:
                cleanup()
            except Exception as e:
                print(f"[kc-qa] 정리 실패: {type(e).__name__}: {e}")

    @asynccontextmanager
    async def lifespan(app_: FastAPI):
        c = get_client()
        print(f"[kc-qa] parser = {c.base_url}  (API 키 로드됨)" if hasattr(c, "base_url") else "[kc-qa] parser 준비됨")
        n = store.restore()
        print(f"[kc-qa] 실행 {n}개 복원, 차수: {', '.join(r.name for r in rounds.values())}")
        cleanup()
        threading.Thread(target=cleanup_loop, daemon=True).start()
        yield
        stop.set()

    app = FastAPI(title="KC 파싱 품질 검증 도구", lifespan=lifespan)
    app.state.client = client
    app.state.store = store
    app.state.rounds = rounds

    key = secret or _secret()
    if not key:
        key = secrets.token_hex(32)
        print("[kc-qa] SESSION_SECRET 없음: 서버를 다시 켜면 모두 다시 로그인해야 합니다 (run.sh가 .env에 만들어 줌)")
    install_auth(app, UserStore(users_path), key, LoginGuard())

    def get_round(rid: str):
        rnd = rounds.get(rid)
        if not rnd:
            raise HTTPException(404, f"없는 QA 차수: {rid}")
        return rnd

    def get_run(rid: str) -> Run:
        run = store.get(rid)
        if not run:
            raise HTTPException(404, "실행 없음")
        return run

    def analyze_later(run: Run, rnd, tickets: List[str], user: str):
        def go():
            try:
                run_analysis(run, rnd, tickets, user, out_root, store)
            except Exception as e:
                run.error = f"분석 실패: {e}"
                store.save(run)
        if sync:
            go()
        else:
            run.analyzing = True
            threading.Thread(target=go, daemon=True).start()

    # ------------------------------------------------------------ pages / rounds

    @app.get("/")
    def index():
        return FileResponse(STATIC / "index.html")

    @app.get("/api/rounds")
    def list_rounds():
        return [{"id": r.id, "name": r.name, "revised": r.revised, "vendor_note": r.vendor_note,
                 "tickets": [{"id": t.id, "vendor": t.vendor, "desc": t.desc, "scope": t.scope, "label": t.label}
                             for t in r.tickets]}
                for r in rounds.values()]

    @app.post("/api/rounds/{rid}/plan")
    def plan(rid: str, body: PlanBody):
        return plan_option(get_round(rid), body.filenames, body.tickets).to_dict()

    # ------------------------------------------------------------ runs

    @app.post("/api/runs")
    async def create_run(request: Request, files: List[UploadFile] = File(...), option: str = Form("")):
        names = [Path(f.filename or "").name for f in files]
        for n in names:
            if not n.lower().endswith(".pdf"):
                raise HTTPException(400, f"PDF만 올릴 수 있습니다: {n}")
        opt, rnd, notes = None, None, []
        if option.strip():
            try:
                o = json.loads(option)
                rnd = get_round(o.get("round", ""))
                p = plan_option(rnd, names, list(o.get("tickets") or []))
            except (ValueError, AttributeError):
                raise HTTPException(400, "검증 옵션 형식이 잘못됐습니다")
            if p.errors:
                raise HTTPException(400, p.errors[0])
            opt, notes = {"round": rnd.id, "tickets": p.tickets}, p.notes
        payload = [(n, await f.read()) for n, f in zip(names, files)]
        user = current_user(request)

        def on_parsed(r: Run):
            if opt:
                run_analysis(r, rnd, opt["tickets"], user, out_root, store)

        run = start_run(payload, get_client(), store.root, user=user, option=opt,
                        match_doc=rnd.match_doc if rnd else None, background=not sync,
                        on_saved=store.save, on_parsed=on_parsed)
        store.add(run)
        return {"run_id": run.id, "notes": notes}

    @app.get("/api/runs")
    def list_runs():
        out = []
        for r in store.list():
            ps = [it.progress for it in r.items]
            out.append({
                "id": r.id, "user": r.user, "created_at": r.created_at, "files": len(r.items),
                "filenames": [it.filename for it in r.items],
                "option": r.option, "option_label": _option_label(r, rounds), "state_label": _state_label(r),
                "done": r.done, "progress": sum(ps) // max(1, len(ps)),
                "can_reanalyze": r.done and not r.analyzing and has_outputs(r),
                "has_outputs": has_outputs(r), "sheets": [s["name"] for s in r.sheets], "error": r.error,
                "sheet_rounds": [s.get("round") for s in r.sheets], "analyses": _analyses(r),
            })
        return out

    @app.get("/api/runs/{rid}")
    def run_detail(rid: str, round: Optional[str] = None):
        """round: 이 차수의 분석 결과로 파일별 검증 범위·판정 결과를 보여 준다(없으면 마지막 분석)."""
        r = get_run(rid)
        a = _pick_analysis(r, round)
        return {
            "id": r.id, "user": r.user, "created_at": r.created_at, "done": r.done, "error": r.error,
            "option": r.option, "option_label": _option_label(r, rounds), "state_label": _state_label(r),
            "sheets": r.sheets,
            "items": [{"filename": it.filename, "folder": it.folder, "doc_key": it.doc_key, "state": it.state,
                       "progress": it.progress, "error": it.error, "counts": _item_counts(r, it, a),
                       "scope": _item_scope(a, it.filename, rounds,
                                            it.tickets_by_round.get(a["round"]) if a else None),
                       "has_json": (r.dir / it.folder / "refined.json").exists(),
                       "has_md": (r.dir / it.folder / "refined.md").exists()} for it in r.items],
        }

    def _inside(run: Run, p: Path) -> Path:
        p = p.resolve()
        if run.dir.resolve() not in p.parents or not p.is_file():
            raise HTTPException(404, "파일 없음")
        return p

    @app.get("/api/runs/{rid}/outputs.zip")
    def outputs_zip(rid: str):
        run = get_run(rid)
        fd, tmp = tempfile.mkstemp(suffix=".zip")
        os.close(fd)
        with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
            for it in run.items:
                for name in OUTPUT_FILES:
                    p = run.dir / it.folder / name
                    if p.is_file():
                        z.write(p, f"{it.folder}/{name}")
        return FileResponse(tmp, filename=f"KC_산출물_{run.id}.zip", media_type="application/zip",
                            background=BackgroundTask(os.unlink, tmp))

    @app.get("/api/runs/{rid}/files/{folder}/{name}")
    def output_file(rid: str, folder: str, name: str):
        run = get_run(rid)
        if name not in OUTPUT_FILES or folder not in {it.folder for it in run.items}:
            raise HTTPException(404, "파일 없음")
        p = _inside(run, run.dir / folder / name)
        return FileResponse(p, filename=f"{folder}_{name}")

    @app.get("/api/runs/{rid}/sheets/{name}")
    def sheet_file(rid: str, name: str):
        run = get_run(rid)
        if name not in {s["name"] for s in run.sheets}:
            raise HTTPException(404, "시트 없음")
        return FileResponse(_inside(run, run.dir / name), filename=name)

    @app.post("/api/runs/{rid}/reanalyze")
    def reanalyze(rid: str, body: ReanalyzeBody, request: Request):
        run = get_run(rid)
        if not run.done or run.analyzing:
            raise HTTPException(409, "아직 끝나지 않은 실행입니다")
        if not has_outputs(run):
            raise HTTPException(409, "파싱 결과(refined.json)가 없는 실행입니다")
        rnd = get_round(body.round)
        names = [it.filename for it in run.items if (run.dir / it.folder / "refined.json").exists()]
        p = plan_option(rnd, names, body.tickets)
        if p.errors:
            raise HTTPException(400, p.errors[0])
        analyze_later(run, rnd, p.tickets, current_user(request))
        return {"ok": True, "notes": p.notes}

    # ------------------------------------------------------------ ledger

    @app.get("/api/ledger")
    def ledger_status():
        return [dict(round=r.id, name=r.name, revised=r.revised,
                     **Ledger(ledger_path(out_root, r.id), r).summary()) for r in rounds.values()]

    @app.get("/api/ledger/{rid}.xlsx")
    def ledger_xlsx(rid: str):
        rnd = get_round(rid)
        path = ledger_path(out_root, rnd.id)
        if not path.exists():
            raise HTTPException(404, "아직 누적 결과가 없습니다")
        name = f"KC_{rnd.file_tag}_누적_{now().strftime('%Y%m%d-%H%M%S')}.xlsx"
        tmp = Path(tempfile.mkdtemp(prefix="kcqa-ledger-"))
        out = Ledger(path, rnd).write_xlsx(tmp / name)
        return FileResponse(out, filename=name, background=BackgroundTask(shutil.rmtree, tmp, True))

    return app


app = create_app()
