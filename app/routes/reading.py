"""구조 독해 워크시트 — 지문 넣고 수준(초등 끊어 읽기·중등 구조 독해·고등 논리 독해) 고르고 만들기."""
import copy

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import RedirectResponse
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload
from sqlalchemy.orm.attributes import flag_modified

from .. import reading as spec
from ..db import get_db
from ..jobs import enqueue
from ..library.store import remember_form
from ..models import ReadingSet, Job, StoredFile, Teacher
from ..web import current_teacher, flash, render

router = APIRouter(prefix="/reading")


def _go(url):
    return RedirectResponse(url, status_code=303)


def _own(db, sid, teacher) -> ReadingSet:
    s = db.get(ReadingSet, sid)
    if s is None or s.academy_id != teacher.academy_id:
        raise HTTPException(404, "워크시트를 찾을 수 없습니다.")
    return s


def _busy(db, s) -> bool:
    job = db.get(Job, s.last_job_id) if s.last_job_id else None
    return bool(job and job.status in ("queued", "running"))


def _start(db, s, teacher, kind, title, payload=None):
    job = enqueue(db, academy_id=s.academy_id, teacher_id=teacher.id, kind=kind, title=title, payload={"reading_id": s.id, **(payload or {})})
    s.last_job_id = job.id
    db.commit()


def _ctx(teacher, **kw):
    return {"teacher": teacher, "spec": spec, "active": "reading", **kw}


@router.get("")
def index(request: Request, teacher: Teacher = Depends(current_teacher), db: Session = Depends(get_db)):
    sets = list(db.execute(select(ReadingSet).options(selectinload(ReadingSet.teacher)).where(ReadingSet.academy_id == teacher.academy_id)
                           .order_by(ReadingSet.id.desc()).limit(100)).scalars())
    return render(request, "reading/index.html", _ctx(teacher, sets=sets))


@router.get("/new")
def new(request: Request, teacher: Teacher = Depends(current_teacher)):
    return render(request, "reading/new.html", _ctx(teacher, form={"passages": [{}], "level": "mid"}))


@router.post("")
async def create(request: Request, teacher: Teacher = Depends(current_teacher), db: Session = Depends(get_db)):
    f = await request.form()
    titles, texts = f.getlist("p_title"), f.getlist("p_text")
    level = str(f.get("level") or "mid")
    level = level if level in spec.LEVELS else "mid"
    title = str(f.get("title", "")).strip()[:120] or spec.LEVELS[level]["title"]
    passages, errors = [], []
    for i, x in enumerate(texts):
        x = " ".join(str(x).split())
        if not x:
            continue
        if len(x) > 4000:
            errors.append(f"지문 {i + 1}이 너무 깁니다 (4000자까지). '단락별로 나누기'로 나눠 주세요.")
        elif len(spec.numbered(x)) < 3:
            errors.append(f"지문 {i + 1}이 너무 짧아요 (세 문장 이상).")
        passages.append({"title": str(titles[i]).strip()[:80] if i < len(titles) else "", "text": x, "status": "waiting"})
    if not passages:
        errors.append("지문을 하나 이상 넣어 주세요.")
    if len(passages) > spec.MAX_PASSAGES:
        errors.append(f"지문은 한 번에 {spec.MAX_PASSAGES}개까지입니다.")
    if not teacher.gemini_key_enc:
        errors.append("Gemini API 키가 없습니다. 설정에서 키를 먼저 넣어 주세요.")
    options = {"level": level}
    if errors:
        form = {"title": title, **options, "passages": [{"title": t, "text": x} for t, x in zip(titles, texts)] or [{}]}
        return render(request, "reading/new.html", _ctx(teacher, form=form, errors=errors), 400)
    s = ReadingSet(academy_id=teacher.academy_id, teacher_id=teacher.id, title=title, options=options, passages=passages)
    db.add(s)
    db.commit()
    _start(db, s, teacher, "reading_build", f"{spec.LEVELS[level]['name']} · {title}")
    remember_form(db, teacher, f)
    return _go(f"/reading/{s.id}")


@router.get("/{sid}")
def detail(sid: int, request: Request, teacher: Teacher = Depends(current_teacher), db: Session = Depends(get_db)):
    s = _own(db, sid, teacher)
    job = db.get(Job, s.last_job_id) if s.last_job_id else None
    lv = spec.LEVELS[(s.options or {}).get("level") or "mid"]
    return render(request, "reading/detail.html", _ctx(teacher, s=s, job=job, busy=_busy(db, s), lv=lv,
                                                      all_done=all(p.get("status") == "done" for p in s.passages)))


@router.post("/{sid}/regenerate/{idx}")
def regenerate(sid: int, idx: int, request: Request, teacher: Teacher = Depends(current_teacher), db: Session = Depends(get_db)):
    s = _own(db, sid, teacher)
    if _busy(db, s) or not 0 <= idx < len(s.passages):
        return _go(f"/reading/{sid}")
    ps = copy.deepcopy(s.passages)
    ps[idx].update(status="waiting")
    s.passages = ps
    flag_modified(s, "passages")
    _start(db, s, teacher, "reading_build", f"지문 {idx + 1} 다시 만들기 · {s.title}", {"only": [idx]})
    return _go(f"/reading/{sid}")


@router.post("/{sid}/regenerate_all")
def regenerate_all(sid: int, request: Request, teacher: Teacher = Depends(current_teacher), db: Session = Depends(get_db)):
    """전체 지문 새로 만들기 (원장님 12/10)."""
    s = _own(db, sid, teacher)
    if _busy(db, s) or not s.passages:
        return _go(f"/reading/{sid}")
    ps = copy.deepcopy(s.passages)
    for p in ps:
        p.update(status="waiting")
    s.passages = ps
    flag_modified(s, "passages")
    _start(db, s, teacher, "reading_build", f"전체 다시 만들기 · {s.title}", {"only": list(range(len(ps)))})
    return _go(f"/reading/{sid}")


@router.post("/{sid}/render")
def rerender(sid: int, request: Request, teacher: Teacher = Depends(current_teacher), db: Session = Depends(get_db)):
    """AI 다시 안 돌리고 PDF만 다시 (양식이 바뀌었을 때)."""
    s = _own(db, sid, teacher)
    if not _busy(db, s):
        _start(db, s, teacher, "reading_render", f"PDF 다시 · {s.title}")
    return _go(f"/reading/{sid}")


@router.post("/{sid}/retry")
def retry(sid: int, request: Request, teacher: Teacher = Depends(current_teacher), db: Session = Depends(get_db)):
    s = _own(db, sid, teacher)
    if not _busy(db, s):
        _start(db, s, teacher, "reading_build", f"워크시트 · {s.title}")
    return _go(f"/reading/{sid}")


@router.post("/{sid}/delete")
def remove(sid: int, request: Request, teacher: Teacher = Depends(current_teacher), db: Session = Depends(get_db)):
    s = _own(db, sid, teacher)
    if _busy(db, s):
        return _go(f"/reading/{sid}")
    title, fids = s.title, [s.file_id, (s.options or {}).get("key_file_id")]
    db.delete(s)
    db.flush()
    for fid in fids:
        if fid and (sf := db.get(StoredFile, fid)) is not None:
            db.delete(sf)
    db.commit()
    flash(request, f"'{title}'을(를) 지웠어요.")
    return _go("/reading")
