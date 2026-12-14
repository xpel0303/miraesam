"""에세이 첨삭 — 손글씨 사진(또는 글) 올리고, 학년·설명 언어 고르고, 첨삭 만들기 → 리포트 PDF."""
import asyncio

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import RedirectResponse
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from .. import essay as spec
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


@router.get("")
def index(request: Request, teacher: Teacher = Depends(current_teacher), db: Session = Depends(get_db)):
    rows = list(db.execute(select(Essay).options(selectinload(Essay.teacher)).where(Essay.academy_id == teacher.academy_id)
                           .order_by(Essay.id.desc()).limit(200)).scalars())
    return render(request, "essay/index.html", _ctx(teacher, rows=rows))


@router.get("/new")
def new(request: Request, teacher: Teacher = Depends(current_teacher)):
    return render(request, "essay/new.html", _ctx(teacher, form={"grade": "m2", "lang": "ko", "sections": spec.SECTION_KEYS}))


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
    form = {"grade": grade, "lang": lang, "sections": sections, "student_name": name, "topic": topic, "text": text}
    if errors:
        return render(request, "essay/new.html", _ctx(teacher, form=form, errors=errors), 400)
    ids = []
    for k, data in enumerate(photos, 1):
        sf = StoredFile(academy_id=teacher.academy_id, filename=f"essay_{k}.jpg", mime="image/jpeg", data=data)
        db.add(sf)
        db.flush()
        ids.append(sf.id)
    title = str(f.get("title") or "").strip()[:120] or (f"{name} 에세이" if name else "에세이 첨삭")
    e = Essay(academy_id=teacher.academy_id, teacher_id=teacher.id, title=title, student_name=name, text=text,
              options={"grade": grade, "lang": lang, "topic": topic, "sections": sections, "photos": ids},
              status="reading" if (ids and not text) else "making")
    db.add(e)
    db.commit()
    _start(db, e, teacher, "essay_build", f"에세이 첨삭 · {title}")
    return _go(f"/essay/{e.id}")


@router.get("/{eid}")
def detail(eid: int, request: Request, teacher: Teacher = Depends(current_teacher), db: Session = Depends(get_db)):
    e = _own(db, eid, teacher)
    job = db.get(Job, e.last_job_id) if e.last_job_id else None
    d = e.data or {}
    segs = spec.segments(e.text, d.get("markup") or []) if d else []
    return render(request, "essay/detail.html", _ctx(teacher, e=e, job=job, busy=_busy(db, e), d=d, segs=segs,
                                                    sections=(e.options or {}).get("sections") or spec.SECTION_KEYS))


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
