"""에세이 첨삭 작업: (사진이면) 받아쓰기 → 첨삭 → 리포트 PDF."""
import base64

from .. import essay as spec
from .. import llm
from ..db import session_scope
from ..jobs import JobContext, job_handler
from ..models import Academy, Essay, StoredFile
from ..pdf import render_pdf


def _set(eid, **kw):
    with session_scope() as db:
        e = db.get(Essay, eid)
        for k, v in kw.items():
            setattr(e, k, v)


def render_essay_pdf(ctx: JobContext, eid: int) -> dict:
    ctx.step("리포트 PDF 만드는 중", 92)
    with session_scope() as db:
        e = db.get(Essay, eid)
        academy = db.get(Academy, e.academy_id)
        photos = []
        for fid in (e.options or {}).get("photos") or []:
            if (sf := db.get(StoredFile, fid)) is not None:
                photos.append("data:image/jpeg;base64," + base64.b64encode(sf.data).decode())
        db.expunge(e)
        db.expunge(academy)
    d = e.data or {}
    pdf = render_pdf("pdf/essay.html", {"academy": academy, "e": e, "d": d, "spec": spec, "photos": photos,
                                         "segs": spec.segments(e.text, d.get("markup") or []), "doc_title": e.title,
                                         "sections": (e.options or {}).get("sections") or spec.SECTION_KEYS})
    name = f"{e.title}_첨삭.pdf"
    fid = ctx.save_file(name, "application/pdf", pdf)
    with session_scope() as db:
        row = db.get(Essay, eid)
        old = row.file_id
        row.file_id = fid
        db.flush()
        if old and (f := db.get(StoredFile, old)) is not None:
            db.delete(f)
    return {"file_id": fid, "filename": name, "essay_id": eid}


@job_handler("essay_build")
def build(ctx: JobContext) -> dict:
    eid = ctx.payload["essay_id"]
    key, model = ctx.gemini()
    with session_scope() as db:
        e = db.get(Essay, eid)
        opts = dict(e.options or {})
        text, title = e.text, e.title
        imgs = [llm.Image(sf.data, "image/jpeg") for fid in opts.get("photos") or [] if (sf := db.get(StoredFile, fid)) is not None]
    try:
        if not text.strip():
            if not imgs:
                raise llm.LLMError("받아쓸 사진이 없어요. 글을 직접 넣어 주세요.")
            ctx.step("AI가 손글씨를 한 줄씩 읽는 중", 10)
            _set(eid, status="reading")
            raw = llm.generate(key, f"사진 {len(imgs)}장에 학생이 손으로 쓴 영어 에세이가 있어요. 쓴 그대로 받아써 주세요.",
                               system=spec.OCR_SYSTEM, images=imgs, model=model, json_mode=True, temperature=0.1, max_tokens=8000)
            raw = raw if isinstance(raw, dict) else {}
            text = spec.clean_text(raw.get("text") or "")
            if len(text.split()) < 10:
                raise llm.LLMError("사진에서 영어 글을 거의 읽지 못했어요. 더 밝고 반듯하게 찍은 사진으로 다시 해 주세요.")
            got_name = " ".join(str(raw.get("name") or "").split())[:30]
            with session_scope() as db:
                row = db.get(Essay, eid)
                if got_name and not row.student_name:
                    row.student_name = got_name
                    if (row.options or {}).get("batch"):
                        title = f"{got_name} · {(row.options or {}).get('batch_title') or '에세이'}"[:120]
            got_title = " ".join(str(raw.get("title") or "").split())[:120]
            if got_title and title == "에세이 첨삭":
                title = got_title
            elif got_title and title.endswith(" 에세이"):
                title = f"{title} · {got_title}"[:120]
            _set(eid, text=text, title=title)
        ctx.step("잘한 점·보완할 점과 문장별 첨삭을 쓰는 중", 40)
        _set(eid, status="making")
        d = None
        for _ in range(2):
            raw = llm.generate(key, spec.prompt(text, grade=opts.get("grade") or "m2", lang=opts.get("lang") or "ko",
                                                topic=opts.get("topic") or "", title=title, guide=opts.get("guide") or ""),
                               system=spec.SYSTEM, model=model, json_mode=True, temperature=0.4, max_tokens=12000 + 3 * len(text))
            d = spec.clean(raw, text)
            if spec.enough(d):
                break
        if not spec.enough(d):
            raise llm.LLMError("첨삭이 덜 만들어졌어요. '다시 시도'를 눌러 주세요.")
        _set(eid, data=d, status="done", error=None)
    except llm.LLMError as err:
        _set(eid, status="failed", error=str(err))
        raise
    return render_essay_pdf(ctx, eid)


@job_handler("essay_render")
def rerender(ctx: JobContext) -> dict:
    return render_essay_pdf(ctx, ctx.payload["essay_id"])


@job_handler("essay_batch_pdf")
def batch_pdf(ctx: JobContext) -> dict:
    """한꺼번에 올린 첨삭을 PDF 하나로 (학생 순서대로)."""
    from sqlalchemy import select

    from ..pdf import _merge
    token = ctx.payload["batch"]
    with session_scope() as db:
        rows = [e for e in db.execute(select(Essay).where(Essay.academy_id == ctx.academy_id).order_by(Essay.id)).scalars()
                if (e.options or {}).get("batch") == token]
        parts = [sf.data for e in rows if e.file_id and (sf := db.get(StoredFile, e.file_id)) is not None]
        title = (rows[0].options or {}).get("batch_title") if rows else "에세이"
    if not parts:
        raise llm.LLMError("아직 다 만든 첨삭이 없어요.")
    ctx.step(f"첨삭 {len(parts)}편을 PDF 하나로 묶는 중", 60)
    name = f"{title}_첨삭_{len(parts)}명.pdf"
    fid = ctx.save_file(name, "application/pdf", _merge(parts))
    with session_scope() as db:
        first = db.get(Essay, rows[0].id)
        old = (first.options or {}).get("batch_file_id")
        first.options = {**(first.options or {}), "batch_file_id": fid}
        if old and (f := db.get(StoredFile, old)) is not None:
            db.delete(f)
    return {"file_id": fid, "filename": name}
