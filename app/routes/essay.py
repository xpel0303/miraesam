"""에세이 첨삭 — 손글씨 사진(또는 글) 올리고, 학년·설명 언어 고르고, 첨삭 만들기 → 리포트 PDF."""
import asyncio

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import RedirectResponse
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from .. import essay as spec
from .. import writing as wspec
from ..db import get_db
from ..jobs import enqueue
from ..models import Essay, Job, StoredFile, Teacher
from ..web import current_teacher, flash, render

router = APIRouter(prefix="/essay")
MAX_BYTES = 25 * 1024 * 1024


def _go(url):
    return RedirectResponse(url, status_code=303)


def _own(db, eid, teacher) -> Essay:
    e = db.get(Essay, eid)
    if e is None or e.academy_id != teacher.academy_id:
        raise HTTPException(404, "첨삭을 찾을 수 없습니다.")
    return e


def _busy(db, e) -> bool:
    job = db.get(Job, e.last_job_id) if e.last_job_id else None
    return bool(job and job.status in ("queued", "running"))


def _start(db, e, teacher, kind, title, payload=None):
    job = enqueue(db, academy_id=e.academy_id, teacher_id=teacher.id, kind=kind, title=title, payload={"essay_id": e.id, **(payload or {})})
    e.last_job_id = job.id
    db.commit()


def _ctx(teacher, **kw):
    return {"teacher": teacher, "spec": spec, "active": "essay", **kw}


def _photos(files: list[tuple[str, bytes]]) -> list[bytes]:
    from ..exam import pages

    raw = []
    for name, data in files:
        if name.lower().endswith(".pdf") or data[:4] == b"%PDF":
            raw += pages.render_pdf(data)
        else:
            raw.append(pages.open_image(data))
        if len(raw) > spec.MAX_PHOTOS:
            raise ValueError(f"사진은 한 번에 {spec.MAX_PHOTOS}장(쪽)까지예요.")
    return [pages.to_jpeg(pages.normalize(im), quality=82) for im in raw]


def need_review(e: Essay) -> bool:
    return bool(e.homework_id and e.status == "done" and not (e.options or {}).get("released"))


@router.get("")
def index(request: Request, writing: str = "", todo: str = "", teacher: Teacher = Depends(current_teacher), db: Session = Depends(get_db)):
    q = select(Essay).options(selectinload(Essay.teacher)).where(Essay.academy_id == teacher.academy_id)
    if writing.isdigit():
        q = q.where(Essay.options["writing_id"].as_integer() == int(writing))
    rows = list(db.execute(q.order_by(Essay.id.desc()).limit(300)).scalars())
    n_todo = sum(1 for e in rows if need_review(e))
    if todo == "1":
        rows = [e for e in rows if need_review(e)]
    return render(request, "essay/index.html", _ctx(teacher, rows=rows, n_todo=n_todo, todo=todo == "1", need_review=need_review,
                                                    wfilter=int(writing) if writing.isdigit() else None))


def _writing(db, teacher, wid) -> "WritingSet | None":
    from ..models import WritingSet
    w = db.get(WritingSet, wid) if wid else None
    return w if (w and w.academy_id == teacher.academy_id and w.status == "done") else None


@router.get("/new")
def new(request: Request, writing: str = "", teacher: Teacher = Depends(current_teacher), db: Session = Depends(get_db)):
    w = _writing(db, teacher, int(writing)) if writing.isdigit() else None
    form = {"grade": w.grade if w else "m2", "lang": "ko", "sections": spec.SECTION_KEYS,
            "topic": (w.data or {}).get("topic", {}).get("q", "") if w else "", "writing_id": w.id if w else ""}
    return render(request, "essay/new.html", _ctx(teacher, form=form, w=w))


@router.post("")
async def create(request: Request, teacher: Teacher = Depends(current_teacher), db: Session = Depends(get_db)):
    f = await request.form()
    grade = str(f.get("grade") or "m2")
    grade = grade if grade in spec.GRADE_NAME else "m2"
    lang = str(f.get("lang") or "ko")
    lang = lang if lang in spec.LANGS else "ko"
    sections = [k for k in f.getlist("sections") if k in spec.SECTION_KEYS] or spec.SECTION_KEYS
    name = str(f.get("student_name") or "").strip()[:60]
    topic = str(f.get("topic") or "").strip()[:300]
    text = spec.clean_text(str(f.get("text") or ""))
    errors, got, total = [], [], 0
    for up in f.getlist("photos"):
        if not hasattr(up, "read"):
            continue
        data = await up.read()
        total += len(data)
        if data:
            got.append((up.filename or "", data))
    if total > MAX_BYTES:
        errors.append("사진이 너무 커요 (모두 합쳐 25MB까지).")
    if not got and len(text.split()) < 15:
        errors.append("손글씨 사진을 올리거나, 글을 직접 붙여 넣어 주세요 (15단어 이상).")
    if not teacher.gemini_key_enc:
        errors.append("Gemini API 키가 없습니다. 설정에서 키를 먼저 넣어 주세요.")
    photos = []
    if got and not errors:
        try:
            photos = await asyncio.to_thread(_photos, got)
        except Exception as e:  # noqa: BLE001
            errors.append(f"사진을 읽지 못했어요: {e}")
    form = {"grade": grade, "lang": lang, "sections": sections, "student_name": name, "topic": topic, "text": text, "writing_id": f.get("writing_id") or ""}
    if errors:
        return render(request, "essay/new.html", _ctx(teacher, form=form, errors=errors), 400)
    ids = []
    for k, data in enumerate(photos, 1):
        sf = StoredFile(academy_id=teacher.academy_id, filename=f"essay_{k}.jpg", mime="image/jpeg", data=data)
        db.add(sf)
        db.flush()
        ids.append(sf.id)
    title = str(f.get("title") or "").strip()[:120] or (f"{name} 에세이" if name else "에세이 첨삭")
    w = _writing(db, teacher, int(f.get("writing_id"))) if str(f.get("writing_id") or "").isdigit() else None
    extra = {"writing_id": w.id, "guide": wspec.guide_text(w.data)} if w else {}
    e = Essay(academy_id=teacher.academy_id, teacher_id=teacher.id, title=title, student_name=name, text=text,
              options={"grade": grade, "lang": lang, "topic": topic, "sections": sections, "photos": ids, **extra},
              status="reading" if (ids and not text) else "making")
    db.add(e)
    db.commit()
    _start(db, e, teacher, "essay_build", f"에세이 첨삭 · {title}")
    return _go(f"/essay/{e.id}")


# ---------- 여러 명 한꺼번에 (원장님 12/14 '한 명씩은 너무 빡세다') ----------
MAX_BATCH = 60


def _batch_rows(db, teacher, token) -> list[Essay]:
    rows = [e for e in db.execute(select(Essay).options(selectinload(Essay.teacher)).where(Essay.academy_id == teacher.academy_id)
                                  .order_by(Essay.id)).scalars() if (e.options or {}).get("batch") == token]
    if not rows:
        raise HTTPException(404, "한꺼번에 올린 첨삭을 찾을 수 없어요.")
    return rows


@router.get("/batch")
def batch_new(request: Request, writing: str = "", teacher: Teacher = Depends(current_teacher), db: Session = Depends(get_db)):
    from .homework import _classes, roster
    w = _writing(db, teacher, int(writing)) if writing.isdigit() else None
    form = {"grade": w.grade if w else "m2", "lang": "ko", "sections": spec.SECTION_KEYS,
            "topic": (w.data or {}).get("topic", {}).get("q", "") if w else "", "writing_id": w.id if w else ""}
    from ..models import WritingSet
    wsets = list(db.execute(select(WritingSet).where(WritingSet.academy_id == teacher.academy_id, WritingSet.status == "done")
                            .order_by(WritingSet.id.desc()).limit(40)).scalars())
    return render(request, "essay/batch_new.html", _ctx(teacher, form=form, w=w, wsets=wsets, classes=_classes(db, teacher),
                                                        roster=roster(db, teacher.academy_id), max_batch=MAX_BATCH))


@router.post("/batch")
async def batch_create(request: Request, teacher: Teacher = Depends(current_teacher), db: Session = Depends(get_db)):
    import secrets

    from fastapi.responses import JSONResponse
    from ..models import Student
    f = await request.form()
    if not teacher.gemini_key_enc:
        return JSONResponse({"error": "Gemini API 키가 없습니다. 설정에서 키를 먼저 넣어 주세요."}, 400)
    grade = str(f.get("grade") or "m2")
    grade = grade if grade in spec.GRADE_NAME else "m2"
    lang = str(f.get("lang") or "ko")
    lang = lang if lang in spec.LANGS else "ko"
    sections = [k for k in f.getlist("sections") if k in spec.SECTION_KEYS] or spec.SECTION_KEYS
    topic = str(f.get("topic") or "").strip()[:300]
    w = _writing(db, teacher, int(f.get("writing_id"))) if str(f.get("writing_id") or "").isdigit() else None
    if w and not topic:
        topic = (w.data or {}).get("topic", {}).get("q", "")
    btitle = str(f.get("title") or "").strip()[:60] or (w.title[:60] if w else "에세이")
    photos, grps, sids = f.getlist("photos"), f.getlist("grp"), f.getlist("sid")
    groups: dict[int, dict] = {}
    for k, up in enumerate(photos):
        if not hasattr(up, "read"):
            continue
        data = await up.read()
        if not data:
            continue
        g = int(grps[k]) if k < len(grps) and str(grps[k]).isdigit() else k
        sid = int(sids[k]) if k < len(sids) and str(sids[k]).isdigit() else None
        grp = groups.setdefault(g, {"files": [], "sid": None})
        grp["files"].append((up.filename or "photo.jpg", data))
        grp["sid"] = grp["sid"] or sid
    if not groups:
        return JSONResponse({"error": "사진을 골라 주세요."}, 400)
    if len(groups) > MAX_BATCH:
        return JSONResponse({"error": f"한 번에 {MAX_BATCH}명까지예요."}, 400)
    token = secrets.token_hex(6)
    extra = {"writing_id": w.id, "guide": wspec.guide_text(w.data)} if w else {}
    made = []
    for n, g in enumerate(sorted(groups), 1):
        grp = groups[g]
        try:
            imgs = await asyncio.to_thread(_photos, grp["files"])
        except Exception as e:  # noqa: BLE001
            return JSONResponse({"error": f"{n}번째 학생 사진을 읽지 못했어요: {e}"}, 400)
        ids = []
        for k, data in enumerate(imgs, 1):
            sf = StoredFile(academy_id=teacher.academy_id, filename=f"essay_{token}_{n}_{k}.jpg", mime="image/jpeg", data=data)
            db.add(sf)
            db.flush()
            ids.append(sf.id)
        st = db.get(Student, grp["sid"]) if grp["sid"] else None
        st = st if (st and st.academy_id == teacher.academy_id) else None
        name = st.name if st else ""
        e = Essay(academy_id=teacher.academy_id, teacher_id=teacher.id, title=f"{name or f'학생 {n}'} · {btitle}"[:120], student_name=name,
                  student_id=st.id if st else None, text="", status="reading",
                  options={"grade": grade, "lang": lang, "topic": topic, "sections": sections, "photos": ids, "batch": token,
                           "batch_title": btitle, "batch_no": n, **extra})
        db.add(e)
        db.flush()
        made.append(e)
    db.commit()
    for e in made:
        _start(db, e, teacher, "essay_build", f"한꺼번에 첨삭 · {e.title}")
    return JSONResponse({"url": f"/essay/batch/{token}"})


@router.get("/batch/{token}")
def batch_view(token: str, request: Request, teacher: Teacher = Depends(current_teacher), db: Session = Depends(get_db)):
    rows = _batch_rows(db, teacher, token)
    first = rows[0]
    fid = (first.options or {}).get("batch_file_id")
    pdf_job = db.get(Job, (first.options or {}).get("batch_job")) if (first.options or {}).get("batch_job") else None
    n_done = sum(1 for e in rows if e.status == "done")
    busy = sum(1 for e in rows if e.status in ("waiting", "reading", "making"))
    return render(request, "essay/batch_view.html", _ctx(teacher, rows=rows, token=token, title=(first.options or {}).get("batch_title"),
                                                         n_done=n_done, busy=busy, fid=fid, pdf_job=pdf_job,
                                                         pdf_busy=bool(pdf_job and pdf_job.status in ("queued", "running"))))


@router.post("/batch/{token}/pdf")
def batch_pdf(token: str, request: Request, teacher: Teacher = Depends(current_teacher), db: Session = Depends(get_db)):
    rows = _batch_rows(db, teacher, token)
    first = rows[0]
    job = enqueue(db, academy_id=teacher.academy_id, teacher_id=teacher.id, kind="essay_batch_pdf",
                  title=f"첨삭 모아 PDF · {(first.options or {}).get('batch_title')}", payload={"batch": token})
    first.options = {**(first.options or {}), "batch_job": job.id}
    db.commit()
    return _go(f"/essay/batch/{token}")


@router.get("/{eid}")
def detail(eid: int, request: Request, teacher: Teacher = Depends(current_teacher), db: Session = Depends(get_db)):
    e = _own(db, eid, teacher)
    job = db.get(Job, e.last_job_id) if e.last_job_id else None
    d = e.data or {}
    segs = spec.segments(e.text, d.get("markup") or []) if d else []
    hw, nxt = None, None
    bnext = bprev = None
    if (e.options or {}).get("batch"):
        ids = [x.id for x in _batch_rows(db, teacher, e.options["batch"])]
        k = ids.index(e.id)
        bnext = ids[k + 1] if k + 1 < len(ids) else None
        bprev = ids[k - 1] if k > 0 else None
    if e.homework_id:
        from ..models import Homework
        hw = db.get(Homework, e.homework_id)
        others = [x for x in db.execute(select(Essay).where(Essay.academy_id == e.academy_id, Essay.homework_id.isnot(None))
                                         .order_by(Essay.id)).scalars() if need_review(x) and x.id != e.id]
        nxt = others[0].id if others else None
    return render(request, "essay/detail.html", _ctx(teacher, e=e, job=job, busy=_busy(db, e), d=d, segs=segs, hw=hw, next_id=nxt, bnext=bnext, bprev=bprev,
                                                    sections=(e.options or {}).get("sections") or spec.SECTION_KEYS))


def _lines(v) -> list[str]:
    return [x for x in (" ".join(t.split()) for t in str(v or "").splitlines()) if x]


@router.post("/{eid}/edit")
async def edit(eid: int, request: Request, teacher: Teacher = Depends(current_teacher), db: Session = Depends(get_db)):
    """선생님이 AI 첨삭을 고치기 (총평·잘한 점·보완할 점·질문·체크리스트, 문장별 첨삭 고치기/빼기) → PDF 다시."""
    e = _own(db, eid, teacher)
    if _busy(db, e) or e.status != "done":
        return _go(f"/essay/{eid}")
    f = await request.form()
    d = dict(e.data or {})
    d["final_comment"] = " ".join(str(f.get("final_comment") or "").split())[:900]
    for k, n in (("strengths", 3), ("improve", 3), ("questions", 3), ("checklist", 6)):
        d[k] = _lines(f.get(k))[: n + 2]
    marks = []
    for k, m in enumerate(d.get("markup") or []):
        if f.get(f"m{k}_del") == "1":
            continue
        m = dict(m)
        if f.get(f"m{k}_note") is not None:
            m["note"] = " ".join(str(f.get(f"m{k}_note")).split())[:300] or m["note"]
            m["fix"] = " ".join(str(f.get(f"m{k}_fix") or "").split())[:200]
            if not m["fix"] and m["type"] != "content":
                continue
        marks.append(m)
    d["markup"] = marks
    e.data = d
    e.options = {**(e.options or {}), "edited": True}
    _start(db, e, teacher, "essay_render", f"첨삭 고침 · {e.title}")
    flash(request, "첨삭을 고쳤어요. PDF도 새로 만들어요.")
    return _go(f"/essay/{eid}")


@router.post("/{eid}/release")
def release(eid: int, request: Request, teacher: Teacher = Depends(current_teacher), db: Session = Depends(get_db)):
    """숙제로 낸 글: 학생에게 첨삭 보내기 / 보내기 취소."""
    e = _own(db, eid, teacher)
    if not e.homework_id or e.status != "done":
        return _go(f"/essay/{eid}")
    on = not (e.options or {}).get("released")
    e.options = {**(e.options or {}), "released": on}
    db.commit()
    if on and e.student_id:
        from .. import push
        hid, task = e.homework_id, (e.options or {}).get("task", 0)
        push.in_background(push.notify_students, [e.student_id], "첨삭이 왔어요 ✍️", "선생님이 내 글을 첨삭했어요. 보고 고쳐 써 봐요!",
                           lambda st: f"/s/{st.access_code}/hw/{hid}/{task}")
        flash(request, "학생에게 첨삭을 보냈어요. 학생 숙제 화면에 바로 보여요.")
    else:
        flash(request, "보내기를 취소했어요. 학생 화면에서 첨삭이 안 보여요.")
    nxt = request.query_params.get("next")
    return _go(nxt if nxt and nxt.startswith("/essay") else f"/essay/{eid}")


@router.post("/{eid}/redo")
async def redo(eid: int, request: Request, teacher: Teacher = Depends(current_teacher), db: Session = Depends(get_db)):
    """받아쓴 글을 고친 뒤 첨삭 다시 (AI 다시 돌림)."""
    e = _own(db, eid, teacher)
    if _busy(db, e):
        return _go(f"/essay/{eid}")
    f = await request.form()
    text = spec.clean_text(str(f.get("text") or ""))
    if len(text.split()) < 15:
        flash(request, "글이 너무 짧아요 (15단어 이상).")
        return _go(f"/essay/{eid}")
    e.text, e.status, e.error = text, "making", None
    _start(db, e, teacher, "essay_build", f"첨삭 다시 · {e.title}")
    return _go(f"/essay/{eid}")


@router.post("/{eid}/reread")
def reread(eid: int, request: Request, teacher: Teacher = Depends(current_teacher), db: Session = Depends(get_db)):
    """사진에서 글을 다시 받아쓰고 첨삭."""
    e = _own(db, eid, teacher)
    if _busy(db, e) or not (e.options or {}).get("photos"):
        return _go(f"/essay/{eid}")
    e.text, e.status, e.error = "", "reading", None
    _start(db, e, teacher, "essay_build", f"다시 받아쓰기 · {e.title}")
    return _go(f"/essay/{eid}")


@router.post("/{eid}/sections")
async def set_sections(eid: int, request: Request, teacher: Teacher = Depends(current_teacher), db: Session = Depends(get_db)):
    """리포트 구성만 바꿔 PDF 다시 (AI 다시 안 돌림)."""
    e = _own(db, eid, teacher)
    if _busy(db, e):
        return _go(f"/essay/{eid}")
    f = await request.form()
    secs = [k for k in f.getlist("sections") if k in spec.SECTION_KEYS] or spec.SECTION_KEYS
    e.options = {**(e.options or {}), "sections": secs}
    if e.status == "done":
        _start(db, e, teacher, "essay_render", f"리포트 다시 · {e.title}")
    else:
        db.commit()
    return _go(f"/essay/{eid}")


@router.post("/{eid}/retry")
def retry(eid: int, request: Request, teacher: Teacher = Depends(current_teacher), db: Session = Depends(get_db)):
    e = _own(db, eid, teacher)
    if not _busy(db, e):
        e.status, e.error = ("making" if e.text else "reading"), None
        _start(db, e, teacher, "essay_build", f"에세이 첨삭 · {e.title}")
    return _go(f"/essay/{eid}")


@router.post("/{eid}/delete")
def remove(eid: int, request: Request, teacher: Teacher = Depends(current_teacher), db: Session = Depends(get_db)):
    e = _own(db, eid, teacher)
    if _busy(db, e):
        return _go(f"/essay/{eid}")
    title, fids = e.title, [e.file_id, *((e.options or {}).get("photos") or [])]
    db.delete(e)
    db.flush()
    for fid in fids:
        if fid and (sf := db.get(StoredFile, fid)) is not None:
            db.delete(sf)
    db.commit()
    flash(request, f"'{title}'을(를) 지웠어요.")
    return _go("/essay")
