"""구조 독해 워크시트 작업: 지문마다 AI 한 번 → 검사 → 학생용·정답지 PDF."""
import copy

from sqlalchemy.orm.attributes import flag_modified

from .. import reading as spec
from .. import llm
from ..db import session_scope
from ..jobs import JobContext, job_handler
from ..models import Academy, ReadingSet, StoredFile
from ..pdf import render_pdf


def _save(set_id, idx, data):
    with session_scope() as db:
        s = db.get(ReadingSet, set_id)
        ps = copy.deepcopy(s.passages)
        ps[idx].update(data)
        s.passages = ps
        flag_modified(s, "passages")


def render_reading_pdf(ctx: JobContext, set_id: int) -> dict:
    with session_scope() as db:
        s = db.get(ReadingSet, set_id)
        academy = db.get(Academy, s.academy_id)
        db.expunge(s)
        db.expunge(academy)
    ctx.step("학생용·정답지 PDF 만드는 중", 92)
    level = (s.options or {}).get("level") or "mid"
    items = [{"title": p.get("title") or f"지문 {i + 1}", "d": p["data"]}
             for i, p in enumerate(s.passages) if p.get("status") == "done" and p.get("data")]
    base = {"academy": academy, "s": s, "items": items, "spec": spec, "lv": spec.LEVELS[level], "level": level}
    name = spec.LEVELS[level]["title"].replace(" ", "")
    test = render_pdf("pdf/reading.html", {**base, "doc_title": s.title, "part": "test"}, chunk_key="items", chunk=8)
    key = render_pdf("pdf/reading.html", {**base, "doc_title": f"{s.title} · 정답", "part": "key"}, chunk_key="items", chunk=8)
    fid = ctx.save_file(f"{s.title}_{name}.pdf", "application/pdf", test)
    kid = ctx.save_file(f"{s.title}_{name}_정답.pdf", "application/pdf", key)
    with session_scope() as db:
        row = db.get(ReadingSet, set_id)
        old, old_k = row.file_id, (row.options or {}).get("key_file_id")
        row.file_id = fid
        row.options = {**(row.options or {}), "key_file_id": kid}
        db.flush()
        for o in (old, old_k):
            if o and (f := db.get(StoredFile, o)) is not None:
                db.delete(f)
    return {"file_id": fid, "filename": f"{s.title}_본문숙지테스트.pdf", "reading_id": set_id,
            "files": [{"file_id": fid, "filename": f"{s.title}_본문숙지테스트.pdf"}, {"file_id": kid, "filename": f"{s.title}_본문숙지테스트_정답.pdf"}]}


@job_handler("reading_build")
def build(ctx: JobContext) -> dict:
    set_id = ctx.payload["reading_id"]
    only = ctx.payload.get("only")
    key, model = ctx.gemini()
    with session_scope() as db:
        s = db.get(ReadingSet, set_id)
        db.expunge(s)
    level = (s.options or {}).get("level") or "mid"
    targets = [i for i in range(len(s.passages)) if (only is None and s.passages[i].get("status") != "done") or (only and i in only)]
    failed = []
    for k, i in enumerate(targets, 1):
        p = s.passages[i]
        ctx.step(f"{p.get('title') or f'지문 {i + 1}'} 워크시트 만드는 중 ({k}/{len(targets)})", int(5 + 85 * (k - 1) / max(1, len(targets))))
        try:
            d = None
            for _ in range(2):  # 검사 뒤 너무 많이 빠지면 한 번 더
                raw = llm.generate(key, spec.prompt(level, p["text"]), system=spec.SYSTEM, model=model, json_mode=True,
                                   temperature=0.4, max_tokens=8000 + 2 * len(p["text"]))
                d = spec.clean(level, raw, p["text"])
                if spec.enough(d):
                    break
            warns = [] if spec.enough(d) else ["본문과 맞지 않는 칸은 빼서 문항이 조금 적어요. '이 지문 새로 만들기'로 다시 해 볼 수 있어요."]
            _save(set_id, i, {"data": d, "status": "done", "error": None, "warnings": warns})
        except llm.LLMError as e:
            _save(set_id, i, {"status": "failed", "error": str(e)})
            failed.append(f"지문 {i + 1}")
            if "API 키" in str(e) or "모델을 찾을 수" in str(e):
                raise
    if failed and len(failed) == len(targets):
        raise llm.LLMError(f"{', '.join(failed)} 워크시트를 만들지 못했습니다. 다시 시도해 주세요.")
    return render_reading_pdf(ctx, set_id)


@job_handler("reading_render")
def rerender(ctx: JobContext) -> dict:
    return render_reading_pdf(ctx, ctx.payload["reading_id"])
