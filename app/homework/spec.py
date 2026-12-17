"""숙제 규칙 (AI 없음).

할 일(task) 종류
  vocab  단어 퀴즈      {list_id, mode, count, pass, stages}   — 단어장 퀴즈를 그대로 씀
                         stages: 클래스카드처럼 암기·리콜·스펠·매칭 게임·테스트 (없으면 테스트만)
  ox     OX 퀴즈        {source, items[{q, a, why, p}], passages[{title, text}], pass}  — 내용이해 워크북 OX를 복사
  omr    답 입력        {source, items[{n, a}], pass}           — 종이로 푼 변형문제·어법 문제(또는 직접 넣은 정답)의 답만 입력
  leveltest 레벨테스트 {test_id}                                — 레벨테스트를 풀고 제출하면 완료 (점수 = 최고 점수)
  check  할 일 체크     {text}                                  — 본문 암기처럼 학생이 '했어요'를 누름

pass = 통과 점수(%). 0 이면 한 번 내면 완료.
"""
import re
from datetime import datetime
from zoneinfo import ZoneInfo

from ..comprehension.spec import SECTIONS as WB_SECTIONS
from ..reports.spec import CIRCLED, parse_key
from ..variant import spec as vspec
from ..vocab.spec import QUIZ_MODES

KINDS = {"vocab": "단어 퀴즈", "ox": "OX 퀴즈", "omr": "답 입력", "leveltest": "레벨테스트", "check": "할 일 체크", "writing": "라이팅"}
MAX_TASKS = 8
OX_LEVELS = {"short": "기본만", "deep": "심화만", "all": "기본+심화"}
_C2N = {c: i + 1 for i, c in enumerate("①②③④⑤")}


def today() -> str:
    return datetime.now(ZoneInfo("Asia/Seoul")).strftime("%Y-%m-%d")


def is_late(due: str) -> bool:
    return bool(due) and today() > due


def _pct(v, default: int) -> int:
    try:
        return max(0, min(100, int(str(v).strip())))
    except (TypeError, ValueError):
        return default


# ---------------- 할 일 만들기 (원본 자료 → 숙제용 복사본) ----------------

STAGES = {"learn": "암기", "recall": "리콜", "spell": "스펠", "game": "매칭 게임", "test": "테스트"}
STAGE_SETS = {
    "all": ("암기·리콜·스펠·게임 + 테스트", ["learn", "recall", "spell", "game", "test"]),
    "test": ("테스트만", ["test"]),
    "study": ("암기·리콜·스펠·게임 (테스트 없이)", ["learn", "recall", "spell", "game"]),
}
NEED = ("learn", "recall", "spell")  # 테스트가 없을 때 완료 조건 (게임은 보너스)


def stages_of(task: dict) -> list[str]:
    return task.get("stages") or ["test"]


def has_study(task: dict) -> bool:
    return task.get("kind") == "vocab" and stages_of(task) != ["test"]


def stage_done(task: dict, r) -> dict:
    """단계별 완료 여부 {learn: bool, …, test: bool}"""
    st = (r.stages or {}) if r is not None else {}
    out = {k: bool(st.get(k)) for k in stages_of(task) if k != "test"}
    if "test" in stages_of(task):
        if task.get("retry"):
            out["test"] = bool(r is not None and r.attempts and not retry_left(task, r))
        else:
            out["test"] = bool(r is not None and r.attempts and r.best >= (task.get("pass") or 0))
    return out


def retry_left(task: dict, r) -> list[int]:
    """'틀린 단어는 맞을 때까지' 숙제에서 아직 다시 맞혀야 하는 단어 번호."""
    if not task.get("retry") or r is None:
        return []
    return [int(x) for x in ((r.stages or {}).get("left") or [])]


def study_complete(task: dict, r) -> bool:
    """테스트 없는 단어 숙제: 암기·리콜·스펠을 다 하면 완료."""
    d = stage_done(task, r)
    return all(d.get(k) for k in NEED if k in d)


def task_words(wl, task: dict) -> list[dict]:
    """숙제에 쓸 단어 (지문을 골랐으면 그 지문 단어만). 퀴즈 문제 번호(idx)가 이 목록 기준이라 출제·채점 모두 이걸 씀."""
    srcs = task.get("srcs")
    return [w for w in wl.words if (w.get("src") or "") in srcs] if srcs else wl.words


def task_vocab(wl, mode: str, count, pass_, stages: str = "test", srcs: list[str] | None = None, retry: bool = False) -> dict:
    from ..vocab.spec import sources
    allsrc = sources(wl.words)
    srcs = [x for x in allsrc if x in set(srcs or [])]
    if len(srcs) == len(allsrc):
        srcs = []  # 전부 고르면 제한 없음
    t = {"srcs": srcs}
    n = len([w for w in task_words(wl, t) if w.get("word") and w.get("meaning")])
    try:
        count = min(n, max(1, int(count or 20)))
    except ValueError:
        count = min(n, 20)
    part = f" ({', '.join(x or '지문 표시 없음' for x in srcs[:4])}{' 외' if len(srcs) > 4 else ''})" if srcs else ""
    return {"kind": "vocab", "title": f"단어 퀴즈 · {wl.title}{part}", "list_id": wl.id, "mode": mode if mode in QUIZ_MODES else "mc_en",
            "count": count, "pass": _pct(pass_, 80), "stages": STAGE_SETS.get(stages, STAGE_SETS["test"])[1], "srcs": srcs, "retry": bool(retry)}


def task_ox(wb, level: str, pass_) -> dict:
    keys = [k for k, _, _ in WB_SECTIONS if k.startswith("ox_") and (level == "all" or k.endswith(level))]
    items, passages = [], []
    for p in wb.passages or []:
        if p.get("status") != "done":
            continue
        pi = len(passages)
        passages.append({"title": p.get("title") or f"지문 {pi + 1}", "text": p.get("passage", "")})
        for k in keys:
            for x in p.get(k) or []:
                if x.get("q") and x.get("a") in ("O", "X"):
                    items.append({"q": x["q"], "a": x["a"], "why": x.get("why", ""), "p": pi})
    return {"kind": "ox", "title": f"OX 퀴즈 · {wb.title}", "source": f"workbook:{wb.id}", "items": items, "passages": passages,
            "level": level if level in OX_LEVELS else "all", "pass": _pct(pass_, 0)}


def variant_key(vs) -> list[dict]:
    out = []
    for i, q in enumerate(vs.questions or []):
        a = _C2N.get(vspec.answer_text(q)[:1], 0)
        if a:
            out.append({"n": i + 1, "a": a})
    return out


def grammar_key(gs) -> list[dict]:
    """객관식으로 답할 수 있는 문항만 (빈칸·고르기·밑줄 5지선다·어법 개수). 괄호·배열·바꿔 쓰기는 빠짐."""
    out = []
    for i, q in enumerate(gs.questions or []):
        t = q.get("type")
        if t in ("blank", "pick") and q.get("answer"):
            out.append({"n": i + 1, "a": int(q["answer"])})
        elif t in ("under5", "count"):
            wrong = [k for k, m in enumerate(q.get("marks") or []) if m.get("wrong")]
            if t == "under5" and len(wrong) == 1:
                out.append({"n": i + 1, "a": wrong[0] + 1})
            elif t == "count" and 1 <= len(wrong) <= 5:
                out.append({"n": i + 1, "a": len(wrong)})
    return out


def task_omr(title: str, source: str, items: list[dict], pass_) -> dict:
    return {"kind": "omr", "title": title, "source": source, "items": items, "pass": _pct(pass_, 0)}


def key_items(text: str) -> list[dict]:
    """직접 넣은 정답 한 줄 → [{n, a}] (복수 정답은 첫 번째 대신 '2/4' 문자열로 둠)."""
    out = []
    for i, k in enumerate(parse_key(text)):
        if k:
            out.append({"n": i + 1, "a": int(k) if len(k) == 1 else k})
    return out


def task_leveltest(t) -> dict:
    return {"kind": "leveltest", "title": f"레벨테스트 · {t.title}", "test_id": t.id, "pass": 0}


def task_writing(ws) -> dict:
    """라이팅 구조를 복사해 둠 (원본을 고치거나 지워도 숙제는 그대로)."""
    d = ws.data or {}
    keep = ("level", "topic", "points", "sides", "vocab", "parts", "connectors", "checklist", "think_qs", "angles", "counter")
    return {"kind": "writing", "title": f"라이팅 · {d.get('topic', {}).get('q') or ws.title}"[:120], "writing_id": ws.id, "grade": ws.grade,
            "passage": ws.passage, **{k: d.get(k) for k in keep}, "pass": 0}


def task_check(text: str) -> dict:
    t = re.sub(r"\s+", " ", text or "").strip()[:200]
    return {"kind": "check", "title": t or "할 일", "text": t}


# ---------------- 채점 ----------------

def _ok(a, given: str) -> bool:
    return given != "" and given in str(a).split("/")


def grade_ox(task: dict, form) -> tuple[int, list[dict]]:
    correct, wrong = 0, []
    for i, it in enumerate(task["items"]):
        g = str(form.get(f"a{i}", "")).strip().upper()
        if g == it["a"]:
            correct += 1
        else:
            wrong.append({"i": i + 1, "q": it["q"], "a": it["a"], "given": g, "why": it.get("why", "")})
    return correct, wrong


def norm_text(t: str) -> str:
    """주관식 비교용: 대소문자·문장부호·여러 칸 띄어쓰기·따옴표 모양 차이는 무시."""
    t = str(t or "").lower().replace("’", "'").replace("‘", "'").replace("“", '"').replace("”", '"')
    t = re.sub(r"[.,!?;:\"()\[\]]", " ", t)
    return " ".join(t.split())


def _ok_text(it: dict, given: str) -> bool:
    g = norm_text(given)
    return g != "" and any(g == norm_text(a) for a in it.get("alts") or [it["a"]])


def grade_omr(task: dict, form) -> tuple[int, list[dict]]:
    correct, wrong = 0, []
    for it in task["items"]:
        g = str(form.get(f"a{it['n']}", "")).strip()
        if it.get("txt"):
            if _ok_text(it, g):
                correct += 1
            else:
                wrong.append({"n": it["n"], "a": str(it["a"]), "given": g, "txt": True})
            continue
        if _ok(it["a"], g):
            correct += 1
        else:
            wrong.append({"n": it["n"], "a": str(it["a"]), "given": g})
    return correct, wrong


def text_alts(answer: str) -> list[str]:
    """서술형 정답 → 인정할 답 목록. 자동 채점하기 어려우면 빈 목록."""
    a = " ".join((answer or "").split())
    if not a or len(a) > 40 or "?" in a or "\n" in a:
        return []
    if a.upper() in ("O", "T", "○", "맞음", "맞다"):
        return ["O", "T", "○", "맞음", "맞다"]
    out = []
    for part in re.split(r"\s*(?:;| / | 또는 )\s*", a):
        part = part.strip()
        if part:
            out.append(part)
            if "→" in part:  # 틀린 것 → 고친 것: 고친 것만 써도 정답
                out.append(part.split("→")[-1].strip())
    return list(dict.fromkeys(out))


def answer_label(a) -> str:
    return "/".join(CIRCLED.get(x, x) for x in str(a).split("/"))


def status(task: dict, r) -> str:
    """화면 표시용: todo | retry | done"""
    if r is None or not (r.attempts or r.done or (task.get("kind") == "vocab" and (r.stages or {}))):
        return "todo"
    return "done" if r.done else "retry"


def summary_text(task: dict) -> str:
    k = task["kind"]
    if k == "vocab" and has_study(task):
        names = "·".join(STAGES[x] for x in stages_of(task) if x != "test")
        tail = (f" → 테스트 {task['count']}문제" + (" · 틀린 단어는 맞을 때까지" if task.get("retry") else (f" {task['pass']}점 이상" if task["pass"] else ""))
                if "test" in stages_of(task) else "")
        return names + tail
    if k == "vocab":
        return f"{QUIZ_MODES.get(task['mode'], '')} {task['count']}문제" + (" · 틀린 단어는 맞을 때까지" if task.get("retry") else (f" · {task['pass']}점 이상 통과" if task["pass"] else ""))
    if k == "ox":
        return f"{len(task['items'])}문항 ({OX_LEVELS.get(task.get('level'), '')})" + (f" · {task['pass']}점 이상 통과" if task["pass"] else "")
    if k == "omr":
        nums = [it["n"] for it in task["items"]]
        rng = f"{nums[0]}~{nums[-1]}번 중 " if nums else ""
        return f"{rng}{len(nums)}문항 답 입력" + (f" · {task['pass']}점 이상 통과" if task["pass"] else "")
    if k == "leveltest":
        return "레벨테스트 풀고 제출하기"
    if k == "writing":
        return "구조대로 내 생각 쓰기 (타이핑 또는 종이 사진) → 선생님 첨삭"
    return "했으면 체크"


def pass_done(task: dict, correct: int, total: int) -> tuple[int, bool]:
    pct = round(100 * correct / total) if total else 0
    return pct, pct >= (task.get("pass") or 0)


def remind_text(academy_name: str, hw, student_name: str, link: str, todo_titles: list[str]) -> str:
    due = f" (마감 {hw.due[5:].replace('-', '/')})" if hw.due else ""
    lines = [f"[{academy_name}] {student_name} 학생 숙제 안내", f"■ {hw.title}{due}"]
    lines += [f" - {t}" for t in todo_titles]
    lines.append(f"여기서 바로 풀 수 있어요: {link}")
    return "\n".join(lines)



def for_student(h, sid: int) -> bool:
    """반 안에서 학생을 골라 낸 숙제면 그 학생만 (options.students 가 비어 있으면 반 전체)."""
    ids = (h.options or {}).get("students") or []
    return not ids or sid in ids


def _q_env():
    from ..web import templates
    return templates.env


def variant_questions(vs) -> dict[int, dict]:
    """학생 화면에 보일 변형문제 (번호 → {html}). PDF 시험지와 같은 틀(pdf/_variant_q.html)로 그림. 정답은 넣지 않음."""
    from ..grammar.spec import place_marks
    from ..variant import spec as vspec
    from ..variant.spec import CIRCLED, LETTERS  # noqa: F401
    tpl = _q_env().from_string('{% from "pdf/_variant_q.html" import vq %}{{ vq(q, n, vs, stems, circled, orders, rich) }}')
    out = {}
    for i, q0 in enumerate(vs.questions or []):
        q = dict(q0)
        try:
            if q["type"] == "vocab":
                q["pieces"] = place_marks(q["passage"], q["marks"])
            q["ptitle"] = vs.passages[q["p"]].get("title", "")
            q["view"] = vspec.view(q, vs.passages[q["p"]]["text"])
            out[i + 1] = {"html": tpl.render(q=q, n=i + 1, vs=vs, stems=vspec.STEMS, circled=CIRCLED, orders=vspec.ORDER_CHOICES, rich=vspec.rich)}
        except Exception:  # 옛 형식 문항 등은 번호만 (종이로)
            continue
    return out


def grammar_questions(gs) -> dict[int, dict]:
    """학생 화면에 보일 어법 문제 (번호 → {html}). PDF와 같은 틀(pdf/_grammar_q.html)."""
    from ..grammar import spec as gspec
    tpl = _q_env().from_string('{% from "pdf/_grammar_q.html" import gq %}{{ gq(q, n, stems, circled, letters) }}')
    out = {}
    for i, q0 in enumerate(gs.questions or []):
        q = dict(q0)
        try:
            if q["type"] in gspec.PASSAGE_TYPES:
                q["pieces"] = gspec.place_marks(q["passage"], q["marks"])
            out[i + 1] = {"html": tpl.render(q=q, n=i + 1, stems=gspec.STEMS, circled=gspec.CIRCLED, letters=gspec.LETTERS)}
        except Exception:
            continue
    return out


def with_questions(task: dict, qmap: dict[int, dict]) -> dict:
    for it in task.get("items") or []:
        if it["n"] in qmap:
            it["q"] = qmap[it["n"]]
    return task
