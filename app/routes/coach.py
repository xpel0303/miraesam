"""맞춤 대비 플랜 — 채점된 시험지 사진 → 유형 분석 → 주차별 플랜·맞춤 문제 구성·학부모 리포트."""
import asyncio
import io

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import RedirectResponse
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload
from sqlalchemy.orm.attributes import flag_modified

from .. import coach as spec
from ..db import get_db
from ..jobs import enqueue
from ..models import CoachPlan, Job, StoredFile, Student, Teacher
from .. import coach as cspec
from ..web import current_teacher, flash, merge_grammar, render

router = APIRouter(prefix="/coach")
MAX_BYTES = 40 * 1024 * 1024


def _go(url):
    return RedirectResponse(url, status_code=303)


def _own(db, cid, teacher) -> CoachPlan:
    c = db.get(CoachPlan, cid)
    if c is None or c.academy_id != teacher.academy_id:
        raise HTTPException(404, "플랜을 찾을 수 없습니다.")
    return c


def _busy(db, c) -> bool:
    job = db.get(Job, c.last_job_id) if c.last_job_id else None
    return bool(job and job.status in ("queued", "running"))


def _start(db, c, teacher, kind, title, payload=None):
    job = enqueue(db, academy_id=c.academy_id, teacher_id=teacher.id, kind=kind, title=title, payload={"coach_id": c.id, **(payload or {})})
    c.last_job_id = job.id
    db.commit()


def _ctx(teacher, **kw):
    return {"teacher": teacher, "spec": spec, "active": "coach", **kw}


def _photos(files: list[tuple[str, bytes]]) -> list[bytes]:
    """채점 표시(빨간 펜)가 보이게 컬러 그대로, 짧은 변 1600px JPEG."""
    from PIL import Image, ImageOps
    ims = []
    for name, data in files:
        if name.lower().endswith(".pdf") or data[:4] == b"%PDF":
            import pypdfium2 as pdfium
            doc = pdfium.PdfDocument(data)
            for i in range(len(doc)):
                ims.append(doc[i].render(scale=2).to_pil().convert("RGB"))
        else:
            ims.append(ImageOps.exif_transpose(Image.open(io.BytesIO(data))).convert("RGB"))
        if len(ims) > spec.MAX_PHOTOS:
            raise ValueError(f"사진은 한 번에 {spec.MAX_PHOTOS}장(쪽)까지예요.")
    out = []
    for im in ims:
        w, h = im.size
        s = min(1.0, 1600 / min(w, h))
        if s < 1:
            im = im.resize((int(w * s), int(h * s)))
        buf = io.BytesIO()
        im.save(buf, "JPEG", quality=82)
        out.append(buf.getvalue())
    return out


def _passages(f) -> list[dict]:
    """지문 + 목표 어법 (지문별 + 공통 — 변형문제와 같은 방식)."""
    titles, texts, grams = f.getlist("p_title"), f.getlist("p_text"), f.getlist("p_grammar")
    common = f.get("common_grammar")
    return [{"title": str(titles[i]).strip()[:80] if i < len(titles) else "", "text": " ".join(str(x).split()),
             "grammar": merge_grammar(grams[i] if i < len(grams) else "", common)}
            for i, x in enumerate(texts) if str(x).strip()][:20]


def _students(db, teacher):
    return list(db.execute(select(Student).where(Student.academy_id == teacher.academy_id, Student.active.is_(True))
                           .order_by(Student.name)).scalars())


@router.get("")
def index(request: Request, teacher: Teacher = Depends(current_teacher), db: Session = Depends(get_db)):
    rows = list(db.execute(select(CoachPlan).options(selectinload(CoachPlan.teacher)).where(CoachPlan.academy_id == teacher.academy_id)
                           .order_by(CoachPlan.id.desc()).limit(300)).scalars())
    return render(request, "coach/index.html", _ctx(teacher, rows=rows))


@router.get("/new")
def new(request: Request, student: str = "", teacher: Teacher = Depends(current_teacher), db: Session = Depends(get_db)):
    form = {"weeks": 4, "student_id": int(student) if student.isdigit() else None, "passages": [{}]}
    return render(request, "coach/new.html", _ctx(teacher, form=form, errors=[], students=_students(db, teacher)))


@router.post("")
async def create(request: Request, teacher: Teacher = Depends(current_teacher), db: Session = Depends(get_db)):
    f = await request.form()
    sid = int(f.get("student_id")) if str(f.get("student_id") or "").isdigit() else None
    st = db.get(Student, sid) if sid else None
    if st is not None and st.academy_id != teacher.academy_id:
        st = None
    name = (st.name if st else str(f.get("student_name") or "").strip())[:60]
    try:
        weeks = int(str(f.get("weeks") or 4))
    except ValueError:
        weeks = 4
    weeks = weeks if weeks in spec.WEEKS else 4
    memo = str(f.get("memo") or "").strip()[:600]
    passages = _passages(f)
    errors, got, total = [], [], 0
    for up in f.getlist("photos"):
        if not hasattr(up, "read"):
            continue
        data = await up.read()
        total += len(data)
        if data:
            got.append((up.filename or "", data))
    if total > MAX_BYTES:
        errors.append("사진이 너무 커요 (모두 합쳐 40MB까지).")
    if not got:
        errors.append("채점된 시험지 사진(또는 PDF)을 올려 주세요.")
    if not teacher.gemini_key_enc:
        errors.append("Gemini API 키가 없습니다. 설정에서 키를 먼저 넣어 주세요.")
    photos = []
    if got and not errors:
        try:
            photos = await asyncio.to_thread(_photos, got)
        except Exception as e:  # noqa: BLE001
            errors.append(f"사진을 읽지 못했어요: {e}")
    if errors:
        form = {"weeks": weeks, "student_id": sid, "student_name": name, "memo": memo, "title": f.get("title", ""),
                "common_grammar": f.get("common_grammar", ""), "passages": passages or [{}]}
        return render(request, "coach/new.html", _ctx(teacher, form=form, errors=errors, students=_students(db, teacher)), 400)
    ids = []
    for k, data in enumerate(photos, 1):
        sf = StoredFile(academy_id=teacher.academy_id, filename=f"coach_{k}.jpg", mime="image/jpeg", data=data)
        db.add(sf)
        db.flush()
        ids.append(sf.id)
    title = str(f.get("title") or "").strip()[:120] or (f"{name} 맞춤 대비" if name else "맞춤 대비 플랜")
    c = CoachPlan(academy_id=teacher.academy_id, teacher_id=teacher.id, student_id=st.id if st else None, student_name=name,
                  title=title, options={"photos": ids, "weeks": weeks, "memo": memo, "passages": passages,
                           "common_grammar": str(f.get("common_grammar") or "")[:200]}, status="reading")
    db.add(c)
    db.commit()
    _start(db, c, teacher, "coach_build", f"맞춤 대비 · {title}")
    return _go(f"/coach/{c.id}")


@router.get("/{cid}")
def detail(cid: int, request: Request, teacher: Teacher = Depends(current_teacher), db: Session = Depends(get_db)):
    c = _own(db, cid, teacher)
    job = db.get(Job, c.last_job_id) if c.last_job_id else None
    return render(request, "coach/detail.html", _ctx(teacher, c=c, d=c.data or {}, job=job, busy=_busy(db, c),
                                                     mix_rows=_mix_rows(c), all_types=list(cspec.VARIANT_MAP),
                                                     min_per=cspec.MIN_PER_TYPE))


def _mix_rows(c) -> list[dict]:
    """맞춤 문제 표: AI 구성 + 시험에 나온 유형(최소 문항) + 선생님이 추가했던 유형, 저장한 숫자가 있으면 그 숫자."""
    d = c.data or {}
    st, mix = d.get("stats") or {}, ((d.get("plan") or {}).get("mix") or [])
    rows = cspec.ensure_exam_min(mix, st) if mix or st else []
    sel = (c.options or {}).get("counts") or {}
    if sel:
        for r in rows:
            r["count"] = max(cspec.MIN_PER_TYPE, sel.get(r["type"], 0)) if r.get("exam") else sel.get(r["type"], 0)
        for typ, n in sel.items():
            if typ in cspec.VARIANT_MAP and not any(r["type"] == typ for r in rows):
                rows.append({"type": typ, "count": n, "why": "선생님이 추가한 유형", "exam": False})
    return rows


@router.post("/{cid}/items")
async def save_items(cid: int, request: Request, teacher: Teacher = Depends(current_teacher), db: Session = Depends(get_db)):
    """AI 가 잘못 읽은 맞음/틀림·유형을 고치고 플랜 다시 만들기."""
    c = _own(db, cid, teacher)
    if _busy(db, c):
        return _go(f"/coach/{cid}")
    f = await request.form()
    d = dict(c.data or {})
    items = []
    for it in d.get("items") or []:
        n = it["n"]
        r = str(f.get(f"r_{n}") or it["result"])
        t = str(f.get(f"t_{n}") or it["type"])
        items.append({**it, "result": r if r in ("O", "X", "?") else it["result"], "type": spec.norm_type(t)})
    d["items"] = items
    d["stats"] = spec.stats(items)
    c.data = d
    flag_modified(c, "data")
    c.status = "making"
    db.commit()
    _start(db, c, teacher, "coach_plan", f"맞춤 대비 다시 · {c.title}")
    return _go(f"/coach/{cid}")


@router.post("/{cid}/variant")
async def make_variant(cid: int, request: Request, teacher: Teacher = Depends(current_teacher), db: Session = Depends(get_db)):
    """선생님이 넣은 시험 지문·목표 어법 + 고친 유형별 문항 수로 맞춤 변형문제 만들기."""
    c = _own(db, cid, teacher)
    f = await request.form()
    passages = _passages(f)
    from ..coach import VARIANT_MAP, MIN_PER_TYPE, exam_types
    exam = exam_types((c.data or {}).get("stats") or {})
    counts = {}
    for typ in VARIANT_MAP:  # 표에 있던 유형 + '유형 추가'로 넣은 유형
        v = str(f.get(f"cnt_{typ}") or "").strip()
        if not v.isdigit():
            continue
        n = min(15, int(v))
        if typ in exam:
            n = max(MIN_PER_TYPE, n)  # 시험에 나온 유형은 최소 문항
        if n > 0:
            counts[typ] = n
    for typ in exam:  # 칸이 빠져 와도 시험에 나온 유형은 최소 문항
        counts[typ] = max(MIN_PER_TYPE, counts.get(typ, 0))
    opts = dict(c.options or {})
    opts["passages"], opts["common_grammar"], opts["counts"] = passages, str(f.get("common_grammar") or "")[:200], counts
    c.options = opts
    flag_modified(c, "options")
    db.commit()
    errs = []
    if not passages:
        errs.append("시험 범위 지문을 넣어 주세요.")
    if not counts:
        errs.append("만들 유형의 문항 수를 하나 이상 적어 주세요.")
    if any(t in ("어법", "서술형(어법)") for t in counts) and passages and not all(p["grammar"] for p in passages):
        errs.append("어법 문제가 들어가요. 목표 어법(공통 또는 지문마다)을 적어 주세요.")
    if errs:
        flash(request, " ".join(errs), "error")
        return _go(f"/coach/{cid}#variant")
    from ..handlers.coach import make_variant_set
    vid, err = make_variant_set(c.id, teacher.id)
    if err:
        flash(request, err, "error")
        return _go(f"/coach/{cid}#variant")
    flash(request, "맞춤 문제 세트를 만들기 시작했어요. 몇 분 걸려요.")
    return _go(f"/variant/{vid}")


@router.post("/{cid}/retry")
def retry(cid: int, request: Request, teacher: Teacher = Depends(current_teacher), db: Session = Depends(get_db)):
    c = _own(db, cid, teacher)
    if not _busy(db, c):
        kind = "coach_plan" if (c.data or {}).get("items") else "coach_build"
        _start(db, c, teacher, kind, f"맞춤 대비 · {c.title}")
    return _go(f"/coach/{cid}")


@router.post("/{cid}/reread")
def reread(cid: int, request: Request, teacher: Teacher = Depends(current_teacher), db: Session = Depends(get_db)):
    c = _own(db, cid, teacher)
    if not _busy(db, c):
        c.data, c.status = {}, "reading"
        db.commit()
        _start(db, c, teacher, "coach_build", f"맞춤 대비 다시 읽기 · {c.title}")
    return _go(f"/coach/{cid}")


@router.post("/{cid}/delete")
def delete(cid: int, request: Request, teacher: Teacher = Depends(current_teacher), db: Session = Depends(get_db)):
    c = _own(db, cid, teacher)
    fids = list((c.options or {}).get("photos") or []) + [c.file_id, (c.options or {}).get("parent_file_id")]
    db.delete(c)
    db.flush()
    for fid in fids:
        if fid and (sf := db.get(StoredFile, fid)) is not None and sf.academy_id == teacher.academy_id:
            db.delete(sf)
    db.commit()
    flash(request, "지웠어요.")
    return _go("/coach")
