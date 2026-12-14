"""라이팅 구조 작업: 지문 → AI 구조 설계 → 학생 워크시트 PDF + 선생님용(예시 글) PDF."""
from .. import llm
from .. import writing as spec
from ..db import session_scope
from ..jobs import JobContext, job_handler
from ..models import Academy, StoredFile, WritingSet
from ..pdf import render_pdf


def render_writing_pdf(ctx: JobContext, wid: int) -> dict:
    ctx.step("워크시트 PDF 만드는 중", 90)
    with session_scope() as db:
        w = db.get(WritingSet, wid)
        academy = db.get(Academy, w.academy_id)
        db.expunge(w)
        db.expunge(academy)
    base = {"academy": academy, "w": w, "d": w.data, "spec": spec, "lv": spec.LEVELS[w.data.get("level") or "mid"],
            "grade": spec.GRADE_NAME.get(w.grade, "")}
    test = render_pdf("pdf/writing.html", {**base, "doc_title": w.title, "key": False})
    key = render_pdf("pdf/writing.html", {**base, "doc_title": f"{w.title} · 선생님용", "key": True})
    fid = ctx.save_file(f"{w.title}_라이팅워크시트.pdf", "application/pdf", test)
    kid = ctx.save_file(f"{w.title}_라이팅_선생님용.pdf", "application/pdf", key)
    with session_scope() as db:
        row = db.get(WritingSet, wid)
        old, old_k = row.file_id, (row.options or {}).get("key_file_id")
        row.file_id = fid
        row.options = {**(row.options or {}), "key_file_id": kid}
        db.flush()
        for o in (old, old_k):
            if o and (f := db.get(StoredFile, o)) is not None:
                db.delete(f)
    return {"file_id": fid, "filename": f"{w.title}_라이팅워크시트.pdf", "writing_id": wid,
            "files": [{"file_id": fid, "filename": f"{w.title}_라이팅워크시트.pdf"}, {"file_id": kid, "filename": f"{w.title}_라이팅_선생님용.pdf"}]}


@job_handler("writing_build")
def build(ctx: JobContext) -> dict:
    wid = ctx.payload["writing_id"]
    key, model = ctx.gemini()
    with session_scope() as db:
        w = db.get(WritingSet, wid)
        passage, grade, title, topic = w.passage, w.grade, w.title, (w.options or {}).get("topic") or ""
    ctx.step("지문을 읽고 글 구조를 짜는 중", 15)
    try:
        d = None
        for _ in range(2):
            raw = llm.generate(key, spec.prompt(passage, grade, title, topic), system=spec.SYSTEM, model=model, json_mode=True,
                               temperature=0.5, max_tokens=12000)
            d = spec.clean(raw, grade)
            if spec.enough(d):
                break
        if not spec.enough(d):
            raise llm.LLMError("구조가 덜 만들어졌어요. '다시 만들기'를 눌러 주세요.")
    except llm.LLMError as e:
        with session_scope() as db:
            row = db.get(WritingSet, wid)
            row.status, row.error = "failed", str(e)
        raise
    with session_scope() as db:
        row = db.get(WritingSet, wid)
        row.data, row.status, row.error = d, "done", None
        if row.title == "라이팅 구조" and d["topic"]["q"]:
            row.title = d["topic"]["q"][:120]
    return render_writing_pdf(ctx, wid)


@job_handler("writing_render")
def rerender(ctx: JobContext) -> dict:
    return render_writing_pdf(ctx, ctx.payload["writing_id"])
