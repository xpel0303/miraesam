"""라이팅 구조 — 지문 넣고 학년 고르면 의견 글 구조(워크시트 PDF) → 숙제로 내면 학생이 쓰고 → 에세이 첨삭."""
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import RedirectResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from .. import writing as spec
from ..db import get_db
from ..jobs import enqueue
from ..models import Essay, Job, StoredFile, Teacher, WritingSet
from ..web import current_teacher, flash, render

router = APIRouter(prefix="/writing")


def _go(url):
    return RedirectResponse(url, status_code=303)


def _own(db, wid, teacher) -> WritingSet:
    w = db.get(WritingSet, wid)
    if w is None or w.academy_id != teacher.academy_id:
        raise HTTPException(404, "라이팅 구조를 찾을 수 없습니다.")
    return w


def _busy(db, w) -> bool:
    job = db.get(Job, w.last_job_id) if w.last_job_id else None
    return bool(job and job.status in ("queued", "running"))


def _start(db, w, teacher, kind, title):
    job = enqueue(db, academy_id=w.academy_id, teacher_id=teacher.id, kind=kind, title=title, payload={"writing_id": w.id})
    w.last_job_id = job.id
    db.commit()


def _ctx(teacher, **kw):
    return {"teacher": teacher, "spec": spec, "active": "writing", **kw}


@router.get("")
def index(request: Request, teacher: Teacher = Depends(current_teacher), db: Session = Depends(get_db)):
    rows = list(db.execute(select(WritingSet).options(selectinload(WritingSet.teacher)).where(WritingSet.academy_id == teacher.academy_id)
                           .order_by(WritingSet.id.desc()).limit(200)).scalars())
    return render(request, "writing/index.html", _ctx(teacher, rows=rows))


@router.get("/new")
def new(request: Request, teacher: Teacher = Depends(current_teacher)):
    return render(request, "writing/new.html", _ctx(teacher, form={"grade": "m2"}))


@router.post("")
async def create(request: Request, teacher: Teacher = Depends(current_teacher), db: Session = Depends(get_db)):
    f = await request.form()
    grade = str(f.get("grade") or "m2")
    grade = grade if grade in spec.GRADE_NAME else "m2"
    passage = "\n\n".join(" ".join(p.split()) for p in str(f.get("passage") or f.get("p_text") or "").replace("\r", "").split("\n\n") if p.strip())
    title = str(f.get("title") or "").strip()[:120]
    topic = str(f.get("topic") or "").strip()[:300]
    errors = []
    if len(passage.split()) < 30:
        errors.append("영어 지문을 넣어 주세요 (30단어 이상).")
    if len(passage) > spec.MAX_CHARS:
        errors.append(f"지문이 너무 길어요 ({spec.MAX_CHARS}자까지).")
    if not teacher.gemini_key_enc:
        errors.append("Gemini API 키가 없습니다. 설정에서 키를 먼저 넣어 주세요.")
    if errors:
        return render(request, "writing/new.html", _ctx(teacher, form={"grade": grade, "passage": passage, "title": title, "topic": topic}, errors=errors), 400)
    w = WritingSet(academy_id=teacher.academy_id, teacher_id=teacher.id, title=title or "라이팅 구조", grade=grade, passage=passage,
                   options={"topic": topic}, status="making")
    db.add(w)
    db.commit()
    _start(db, w, teacher, "writing_build", f"라이팅 구조 · {w.title}")
    return _go(f"/writing/{w.id}")


@router.get("/{wid}")
def detail(wid: int, request: Request, teacher: Teacher = Depends(current_teacher), db: Session = Depends(get_db)):
    w = _own(db, wid, teacher)
    job = db.get(Job, w.last_job_id) if w.last_job_id else None
    n_essays = db.execute(select(func.count()).select_from(Essay).where(Essay.academy_id == w.academy_id,
                                                                          Essay.options["writing_id"].as_integer() == w.id)).scalar() or 0
    return render(request, "writing/detail.html", _ctx(teacher, w=w, d=w.data or {}, job=job, busy=_busy(db, w), n_essays=n_essays))


@router.post("/{wid}/regenerate")
def regenerate(wid: int, request: Request, teacher: Teacher = Depends(current_teacher), db: Session = Depends(get_db)):
    w = _own(db, wid, teacher)
    if not _busy(db, w):
        w.status, w.error = "making", None
        _start(db, w, teacher, "writing_build", f"라이팅 구조 다시 · {w.title}")
    return _go(f"/writing/{wid}")


@router.post("/{wid}/render")
def rerender(wid: int, request: Request, teacher: Teacher = Depends(current_teacher), db: Session = Depends(get_db)):
    """PDF만 다시 (AI 다시 안 돌림)."""
    w = _own(db, wid, teacher)
    if not _busy(db, w) and w.status == "done":
        _start(db, w, teacher, "writing_render", f"워크시트 다시 · {w.title}")
    return _go(f"/writing/{wid}")


@router.post("/{wid}/delete")
def remove(wid: int, request: Request, teacher: Teacher = Depends(current_teacher), db: Session = Depends(get_db)):
    w = _own(db, wid, teacher)
    if _busy(db, w):
        return _go(f"/writing/{wid}")
    title, fids = w.title, [w.file_id, (w.options or {}).get("key_file_id")]
    db.delete(w)
    db.flush()
    for fid in fids:
        if fid and (sf := db.get(StoredFile, fid)) is not None:
            db.delete(sf)
    db.commit()
    flash(request, f"'{title}'을(를) 지웠어요. (이미 낸 숙제와 첨삭은 그대로 있어요)")
    return _go("/writing")
