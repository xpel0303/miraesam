"""학생 라이팅 숙제: 구조 보며 칸마다 쓰기(또는 종이 사진) → 제출 → AI 첨삭 → 선생님이 확인 후 보내면 학생 화면에 첨삭이 보임."""
import asyncio

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import RedirectResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import essay as espec
from .. import writing as wspec
from ..db import get_db
from ..homework import spec as hspec
from ..jobs import enqueue
from ..models import Academy, Essay, HomeworkResult, StoredFile
from ..web import render

router = APIRouter(prefix="/s")
MAX_DRAFTS = 3
MAX_BYTES = 25 * 1024 * 1024


def essays_of(db: Session, sid: int, hid: int, i: int) -> list[Essay]:
    rows = db.execute(select(Essay).where(Essay.student_id == sid, Essay.homework_id == hid).order_by(Essay.id)).scalars()
    return [e for e in rows if (e.options or {}).get("task") == i]


def writing_page(request: Request, db: Session, s, h, i: int, t: dict, error: str = ""):
    es = essays_of(db, s.id, h.id, i)
    last = es[-1] if es else None
    shown = [e for e in es if (e.options or {}).get("released")]
    fb = shown[-1] if shown else None
    waiting = bool(last and not (last.options or {}).get("released"))
    can_write = (not waiting) and len(es) < MAX_DRAFTS
    segs = espec.segments(fb.text, (fb.data or {}).get("markup") or []) if fb and fb.data else []
    return render(request, "student/hw_writing.html", {
        "student": s, "academy": db.get(Academy, s.academy_id), "code": s.access_code, "h": h, "i": i, "t": t,
        "es": es, "last": last, "fb": fb, "d": (fb.data if fb else {}), "segs": segs, "waiting": waiting, "can_write": can_write,
        "draft": len(es) + 1, "max_drafts": MAX_DRAFTS, "spec": espec, "sections": ["final", "sw", "markup", "rubric", "check"],
        "level": wspec.LEVELS.get(t.get("level") or "mid"), "error": error, "plan": (last.options or {}).get("plan", "") if last else ""})


@router.post("/{code}/hw/{hid}/{i}/writing")
async def submit(code: str, hid: int, i: int, request: Request, db: Session = Depends(get_db)):
    from .student import _hw_for, _hw_results, _student

    s = _student(db, code)
    if s is None:
        raise HTTPException(404)
    h = _hw_for(db, s, hid)
    if not 0 <= i < len(h.tasks) or h.tasks[i]["kind"] != "writing":
        raise HTTPException(404)
    t = h.tasks[i]
    es = essays_of(db, s.id, h.id, i)
    if es and not (es[-1].options or {}).get("released"):
        return RedirectResponse(f"/s/{code}/hw/{hid}/{i}", status_code=303)
    if len(es) >= MAX_DRAFTS:
        return writing_page(request, db, s, h, i, t, f"{MAX_DRAFTS}번까지 낼 수 있어요.")
    f = await request.form()
    parts = [" ".join(str(x).split()) for x in f.getlist("part")]
    text = espec.clean_text("\n\n".join(p for p in parts if p))
    got, total = [], 0
    for up in f.getlist("photos"):
        if hasattr(up, "read"):
            data = await up.read()
            total += len(data)
            if data:
                got.append((up.filename or "", data))
    if total > MAX_BYTES:
        return writing_page(request, db, s, h, i, t, "사진이 너무 커요 (25MB까지).")
    if not got and len(text.split()) < 15:
        return writing_page(request, db, s, h, i, t, "칸마다 글을 쓰거나, 종이에 쓴 글 사진을 올려 주세요 (15단어 이상).")
    ids = []
    if got:
        from .essay import _photos
        try:
            photos = await asyncio.to_thread(_photos, got)
        except Exception as e:  # noqa: BLE001
            return writing_page(request, db, s, h, i, t, f"사진을 읽지 못했어요: {e}")
        for k, data in enumerate(photos, 1):
            sf = StoredFile(academy_id=h.academy_id, filename=f"writing_{s.id}_{k}.jpg", mime="image/jpeg", data=data)
            db.add(sf)
            db.flush()
            ids.append(sf.id)
        text = ""  # 사진을 올렸으면 사진에서 받아씀
    draft = len(es) + 1
    topic = (t.get("topic") or {}).get("q") or ""
    e = Essay(academy_id=h.academy_id, teacher_id=h.teacher_id, title=f"{s.name} · {topic or t['title']}"[:110] + (f" ({draft}차)" if draft > 1 else ""),
              student_name=s.name, text=text, student_id=s.id, homework_id=h.id, status="reading" if ids else "making",
              options={"grade": t.get("grade") or "m2", "lang": "ko", "topic": topic, "sections": espec.SECTION_KEYS, "photos": ids,
                       "writing_id": t.get("writing_id"), "task": i, "draft": draft, "released": False,
                       "guide": wspec.guide_text(t) if t.get("parts") else "",
                       "plan": str(f.get("plan") or "").strip()[:1500]})
    db.add(e)
    db.flush()
    job = enqueue(db, academy_id=h.academy_id, teacher_id=h.teacher_id, kind="essay_build", title=f"라이팅 숙제 첨삭 · {s.name}", payload={"essay_id": e.id})
    e.last_job_id = job.id
    r = _hw_results(db, s, h).get(i)
    if r is None:
        r = HomeworkResult(academy_id=h.academy_id, homework_id=h.id, student_id=s.id, task=i, attempts=0, best=0)
        db.add(r)
    r.attempts = (r.attempts or 0) + 1
    if not r.done:
        r.done, r.late = True, hspec.is_late(h.due)
    db.commit()
    return RedirectResponse(f"/s/{code}/hw/{hid}/{i}", status_code=303)
