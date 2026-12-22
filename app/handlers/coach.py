"""맞춤 대비 플랜 작업: 시험지 읽기 → 유형 통계 → 플랜(AI) → PDF 2개(분석·플랜 / 학부모 한 장) → (지문 있으면) 맞춤 변형문제."""
import secrets

from .. import coach as spec
from .. import llm
from ..db import session_scope
from ..jobs import JobContext, enqueue, job_handler
from ..models import Academy, CoachPlan, StoredFile, VariantSet
from ..pdf import render_pdf


def _set(cid, **kw):
    with session_scope() as db:
        c = db.get(CoachPlan, cid)
        for k, v in kw.items():
            setattr(c, k, v)


def make_variant_set(cid: int, teacher_id: int | None) -> tuple[int | None, str]:
    """플랜의 맞춤 문제 구성대로 변형문제 세트를 만들고 작업을 넣음. (세트 id, 오류)"""
    from ..variant import spec as vspec
    with session_scope() as db:
        c = db.get(CoachPlan, cid)
        plan = (c.data or {}).get("plan") or {}
        passages = (c.options or {}).get("passages") or []
        sel = (c.options or {}).get("counts")  # 선생님이 고친·추가한 유형별 문항 수
        mix = [{"type": k, "count": v} for k, v in sel.items()] if sel else (plan.get("mix") or [])
        counts = spec.variant_counts(mix)
        if not passages:
            return None, "지문이 없어요."
        if not counts:
            return None, "맞춤 문제 구성이 아직 없어요. 플랜이 다 만들어진 뒤에 눌러 주세요."
        vplan = vspec.plan_counts(passages, counts, secrets.randbits(31), True)
        if not vplan:
            return None, "지문이 짧아서 고른 유형으로 만들 수 있는 문항이 없어요."
        types = [t for t in vspec.TYPES if t in counts]
        vs = VariantSet(academy_id=c.academy_id, teacher_id=teacher_id or c.teacher_id,
                        title=f"{c.student_name or '맞춤'} 맞춤 문제 · {c.title}"[:120], passages=passages,
                        options={"types": types, "level": "", "mode": "mix", "counts": counts, "shuffle": True, "plan": vplan,
                                 "coach_id": c.id})
        db.add(vs)
        db.flush()
        job = enqueue(db, academy_id=c.academy_id, teacher_id=teacher_id or c.teacher_id, kind="variant_build",
                      title=f"맞춤 변형문제 · {c.student_name or c.title}", payload={"variant_id": vs.id})
        vs.last_job_id = job.id
        opts = dict(c.options or {})
        opts["variant_id"] = vs.id
        c.options = opts
        return vs.id, ""


def render_coach_pdf(ctx: JobContext, cid: int) -> dict:
    ctx.step("분석·플랜 PDF 만드는 중", 90)
    with session_scope() as db:
        c = db.get(CoachPlan, cid)
        academy = db.get(Academy, c.academy_id)
        db.expunge(c)
        db.expunge(academy)
    d = c.data or {}
    base = {"academy": academy, "c": c, "d": d, "st": d.get("stats") or {}, "p": d.get("plan") or {}, "spec": spec}
    pdf = render_pdf("pdf/coach.html", {**base, "doc_title": c.title})
    ppdf = render_pdf("pdf/coach_parent.html", {**base, "doc_title": f"{c.student_name or ''} 학습 리포트"})
    fid = ctx.save_file(f"{c.title}_분석플랜.pdf", "application/pdf", pdf)
    pfid = ctx.save_file(f"{c.title}_학부모리포트.pdf", "application/pdf", ppdf)
    with session_scope() as db:
        row = db.get(CoachPlan, cid)
        old = [row.file_id, (row.options or {}).get("parent_file_id")]
        row.file_id = fid
        opts = dict(row.options or {})
        opts["parent_file_id"] = pfid
        row.options = opts
        db.flush()
        for o in old:
            if o and (f := db.get(StoredFile, o)) is not None:
                db.delete(f)
    return {"file_id": fid, "filename": f"{c.title}_분석플랜.pdf", "coach_id": cid}


def _plan(ctx: JobContext, cid: int, key, model) -> None:
    with session_scope() as db:
        c = db.get(CoachPlan, cid)
        d = dict(c.data or {})
        weeks = (c.options or {}).get("weeks") or 4
        memo = (c.options or {}).get("memo") or ""
        name, title = c.student_name, c.title
    items = d.get("items") or []
    st = d.get("stats") or spec.stats(items)
    if not st.get("n"):
        raise llm.LLMError("채점 표시(맞음·틀림)를 읽지 못했어요. 아래 표에서 맞음/틀림을 고친 뒤 '이대로 다시 분석'을 눌러 주세요.")
    ctx.step("약한 유형 분석과 주차별 플랜을 짜는 중", 50)
    plan = None
    for _ in range(2):
        raw = llm.generate(key, spec.plan_prompt(items, st, weeks, memo, name, title), system=spec.PLAN_SYSTEM,
                           model=model, json_mode=True, temperature=0.4, max_tokens=8000)
        plan = spec.clean_plan(raw, weeks)
        if spec.enough(plan):
            break
    if not spec.enough(plan):
        raise llm.LLMError("플랜이 덜 만들어졌어요. '다시 시도'를 눌러 주세요.")
    plan["mix"] = spec.ensure_exam_min(plan["mix"], st)
    d["stats"], d["plan"] = st, plan
    _set(cid, data=d, status="done", error=None)


@job_handler("coach_build")
def build(ctx: JobContext) -> dict:
    cid = ctx.payload["coach_id"]
    key, model = ctx.gemini()
    with session_scope() as db:
        c = db.get(CoachPlan, cid)
        imgs = [llm.Image(sf.data, "image/jpeg") for fid in (c.options or {}).get("photos") or [] if (sf := db.get(StoredFile, fid)) is not None]
    try:
        if not imgs:
            raise llm.LLMError("시험지 사진이 없어요.")
        ctx.step(f"AI가 시험지 {len(imgs)}쪽에서 채점 표시를 읽는 중", 10)
        _set(cid, status="reading")
        raw = llm.generate(key, f"채점된 영어 시험지 사진 {len(imgs)}장입니다. 문항마다 유형과 맞음/틀림을 정리해 주세요.",
                           system=spec.READ_SYSTEM, images=imgs, model=model, json_mode=True, temperature=0.1, max_tokens=12000)
        raw = raw if isinstance(raw, dict) else {}
        items = spec.clean_items(raw)
        if len(items) < 3:
            raise llm.LLMError("시험지에서 문항을 거의 읽지 못했어요. 더 밝고 반듯하게 찍은 사진으로 다시 해 주세요.")
        with session_scope() as db:
            row = db.get(CoachPlan, cid)
            got_name = spec._s(raw.get("student_name"), 30)
            if got_name and not row.student_name:
                row.student_name = got_name
            got_title = spec._s(raw.get("title"), 80)
            if got_title and row.title in ("맞춤 대비 플랜", f"{row.student_name} 맞춤 대비"):
                row.title = f"{row.student_name + ' · ' if row.student_name else ''}{got_title}"[:120]
            row.data = {"items": items, "stats": spec.stats(items), "score_on_paper": spec._num(raw.get("score"))}
            row.status = "making"
        _plan(ctx, cid, key, model)
    except llm.LLMError as err:
        _set(cid, status="failed", error=str(err))
        raise
    return render_coach_pdf(ctx, cid)


@job_handler("coach_plan")
def replan(ctx: JobContext) -> dict:
    cid = ctx.payload["coach_id"]
    key, model = ctx.gemini()
    try:
        _set(cid, status="making")
        _plan(ctx, cid, key, model)
    except llm.LLMError as err:
        _set(cid, status="failed", error=str(err))
        raise
    return render_coach_pdf(ctx, cid)


@job_handler("coach_render")
def rerender(ctx: JobContext) -> dict:
    return render_coach_pdf(ctx, ctx.payload["coach_id"])


