"""맞춤 대비 플랜 (원장님 요청 12/22): 채점된 시험지 사진 → 문항별 유형·맞음/틀림 → 약한 유형 분석
→ 주차별 대비 플랜 + 맞춤 문제 구성(변형문제 유형·문항 수) + 학부모 한 장 리포트.

숫자(유형별 정답률·잃은 점수)는 코드가, 판단·글은 Gemini 가 씀. 문서는 음슴체(원장님 기본 설정)."""
import re

MAX_PHOTOS = 8
WEEKS = (1, 2, 3, 4, 5, 6, 8)
MAX_MIX = 40  # 맞춤 문제 한 세트 최대 문항

# 시험지 유형 → 변형문제 유형 (변형문제로 만들 수 있는 것만)
VARIANT_MAP = {
    "주제": ["topic"], "제목": ["title"], "요지": ["gist"], "주장": ["gist"], "목적": ["purpose"], "심경": ["mood"],
    "내용일치": ["match_ko_w", "match_en_r"], "지칭": ["refer"], "어법": ["grammar", "gram_explain"], "어휘": ["vocab", "def_pick"],
    "빈칸": ["blank", "blank_word", "blank_sent"], "순서": ["order"], "삽입": ["insert"], "무관한 문장": ["irrelevant"],
    "요약": ["summary"], "함축": ["implied"], "연결어": ["link2"],
    "서술형(영작)": ["sa_arrange"], "서술형(어법)": ["sa_grammar"], "서술형(요약)": ["sa_summary"], "서술형(해석)": ["sa_arrange"],
}
TYPES = list(VARIANT_MAP) + ["대화", "기타"]

READ_SYSTEM = """당신은 채점된 영어 시험지를 읽는 선생님입니다. 사진 속 학생이 푼 시험지(빨간 펜 채점)를 보고 문항마다 정리합니다.
채점 표시 읽는 법: 번호나 답에 동그라미(○) = 맞음, 빗금(/)·X·V 표시·감점 = 틀림. 표시가 없거나 안 보이면 result 를 "?" 로.
정답이 시험지에 적혀 있으면 answer, 학생이 고른 답이 보이면 student 에 적고, 맞음/틀림은 채점 표시를 따릅니다.
유형은 발문을 보고 다음 중 하나로: """ + " / ".join(TYPES) + """.
JSON 만 답합니다:
{"title": "시험 이름(보이면, 예: 2학기 기말 영어)", "student_name": "이름 칸에 적힌 이름(보이면)", "score": 시험지에 적힌 총점(숫자, 없으면 null),
 "items": [{"n": 문항 번호, "type": "유형", "points": 배점(숫자, 없으면 null), "result": "O|X|?", "student": "학생 답", "answer": "정답",
            "topic": "이 문항이 묻는 것 한 줄 (우리말, 예: '빈칸에 들어갈 말 — 협력의 역설')"}]}
문항을 빠뜨리지 말고 시험지 순서대로 모두 적습니다. 지문 원문은 옮겨 적지 않습니다."""

PLAN_SYSTEM = """당신은 학원 영어 내신 대비를 설계하는 맞춤 대비 코치입니다. 학생 한 명의 채점 결과(유형별 정답률, 틀린 문항)를 보고
약한 유형과 그 원인을 짚고, 남은 기간 동안의 주차별 대비 플랜과 맞춤 문제 구성을 짭니다.
규칙:
- 모든 글은 음슴체(~함, ~임, ~할 것)로 짧고 구체적으로. 원인은 '독해 속도 부족'처럼 뭉뚱그리지 말고 틀린 문항 내용에서 근거를 들 것.
- 숫자(정답률·점수)는 주어진 값만 쓰고 새로 지어내지 말 것.
- 맞춤 문제 구성(mix)의 type 은 반드시 다음 중 하나: """ + " / ".join(VARIANT_MAP) + """. 약한 유형에 문항을 많이, 잘하는 유형은 유지용으로 조금.
- 학부모 메시지는 학부모가 읽기 쉽게, 걱정만 키우지 말고 무엇을 어떻게 할지 중심으로.
JSON 만 답합니다:
{"summary": "총평 2~3문장",
 "weak": [{"type": "유형", "why": "왜 틀렸는지 (틀린 문항 근거)", "fix": "처방 한두 줄"}],   // 약한 순서로 2~4개
 "strong": ["잘한 점 1~3개 (한 줄씩)"],
 "weeks": [{"week": 1, "goal": "이번 주 목표 한 줄", "tasks": ["할 일 (구체적으로, 예: 빈칸 변형 10문항 + 오답 근거 문장 표시)"]}],
 "mix": [{"type": "유형", "count": 문항 수, "why": "왜 이만큼"}],   // 합계 20~30문항
 "parent": "학부모님께 드리는 글 3~4문장"}"""


def _s(v, n: int = 300) -> str:
    return " ".join(str(v or "").split())[:n]


def _num(v):
    try:
        x = float(v)
        return int(x) if x == int(x) else round(x, 1)
    except (TypeError, ValueError):
        return None


def norm_type(t: str) -> str:
    t = _s(t, 20)
    if t in TYPES:
        return t
    for k in TYPES:  # '빈칸 추론' → 빈칸, '문장 삽입' → 삽입
        if k in t or t in k and len(t) >= 2:
            return k
    if "서술" in t:
        return "서술형(영작)"
    return "기타"


def clean_items(raw) -> list[dict]:
    out, seen = [], set()
    for it in (raw or {}).get("items") or []:
        if not isinstance(it, dict):
            continue
        n = it.get("n")
        key = str(n).strip()
        if not key or key in seen:
            continue
        seen.add(key)
        r = str(it.get("result") or "?").strip().upper()
        r = "O" if r in ("O", "○", "TRUE", "맞음") else "X" if r in ("X", "×", "FALSE", "틀림") else "?"
        out.append({"n": key[:6], "type": norm_type(it.get("type")), "points": _num(it.get("points")), "result": r,
                    "student": _s(it.get("student"), 40), "answer": _s(it.get("answer"), 40), "topic": _s(it.get("topic"), 100)})

    def order(x):
        m = re.match(r"\d+", x["n"])
        return (int(m.group()) if m else 999, x["n"])
    return sorted(out, key=order)


def stats(items: list[dict]) -> dict:
    """유형별: 문항 수·틀린 수·정답률·잃은 점수. 배점이 없으면 문항 수로만."""
    by: dict[str, dict] = {}
    for it in items:
        if it["result"] == "?":
            continue
        s = by.setdefault(it["type"], {"type": it["type"], "n": 0, "wrong": 0, "lost": 0.0, "pts": 0.0})
        s["n"] += 1
        s["pts"] += it["points"] or 0
        if it["result"] == "X":
            s["wrong"] += 1
            s["lost"] += it["points"] or 0
    rows = []
    for s in by.values():
        s["rate"] = round(100 * (s["n"] - s["wrong"]) / s["n"]) if s["n"] else None
        s["lost"] = round(s["lost"], 1)
        rows.append(s)
    rows.sort(key=lambda s: (-(s["lost"] or 0), -s["wrong"], s["rate"] if s["rate"] is not None else 100))
    graded = [i for i in items if i["result"] != "?"]
    total_pts = sum(i["points"] or 0 for i in graded)
    got = sum(i["points"] or 0 for i in graded if i["result"] == "O")
    return {"types": rows, "n": len(graded), "wrong": sum(1 for i in graded if i["result"] == "X"),
            "unknown": sum(1 for i in items if i["result"] == "?"),
            "score": round(got, 1) if total_pts else None, "total": round(total_pts, 1) if total_pts else None}


def plan_prompt(items: list[dict], st: dict, weeks: int, memo: str, name: str, title: str) -> str:
    lines = [f"학생: {name or '학생'} / 시험: {title or '영어 시험'} / 다음 시험까지 {weeks}주"]
    if st.get("score") is not None:
        lines.append(f"점수: {st['score']} / {st['total']}")
    lines.append(f"채점된 문항 {st['n']}개 중 틀린 문항 {st['wrong']}개")
    lines.append("유형별 (문항 수 / 틀림 / 정답률 / 잃은 점수):")
    for s in st["types"]:
        lines.append(f"- {s['type']}: {s['n']} / {s['wrong']} / {s['rate']}% / {s['lost']}점")
    lines.append("틀린 문항:")
    for it in items:
        if it["result"] == "X":
            lines.append(f"- {it['n']}번 {it['type']}: {it['topic']} (학생 답 {it['student'] or '?'}, 정답 {it['answer'] or '?'})")
    if memo:
        lines.append(f"선생님 메모: {memo}")
    lines.append(f"weeks 는 {weeks}개(1주차~{weeks}주차)로 만들 것.")
    ex = exam_types(st)
    if ex:
        lines.append(f"mix 에는 이 시험에 나온 유형({', '.join(ex)})을 빠짐없이 넣고 각각 최소 {MIN_PER_TYPE}문항, 약한 유형은 더 많이.")
    return "\n".join(lines)


def clean_plan(raw, weeks: int) -> dict:
    raw = raw if isinstance(raw, dict) else {}
    mix, total = [], 0
    for m in raw.get("mix") or []:
        if not isinstance(m, dict):
            continue
        t = norm_type(m.get("type"))
        c = _num(m.get("count")) or 0
        if t not in VARIANT_MAP or c <= 0 or any(x["type"] == t for x in mix):
            continue
        c = int(min(15, c, MAX_MIX - total))
        if c <= 0:
            break
        total += c
        mix.append({"type": t, "count": c, "why": _s(m.get("why"), 120)})
    wk = []
    for i, w in enumerate((raw.get("weeks") or [])[:weeks], 1):
        if isinstance(w, dict):
            wk.append({"week": i, "goal": _s(w.get("goal"), 120), "tasks": [_s(x, 160) for x in (w.get("tasks") or []) if _s(x)][:5]})
    return {"summary": _s(raw.get("summary"), 400),
            "weak": [{"type": norm_type(w.get("type")), "why": _s(w.get("why"), 240), "fix": _s(w.get("fix"), 200)}
                     for w in raw.get("weak") or [] if isinstance(w, dict)][:4],
            "strong": [_s(x, 140) for x in (raw.get("strong") or []) if _s(x)][:3],
            "weeks": wk, "mix": mix, "parent": _s(raw.get("parent"), 600)}


def enough(p: dict) -> bool:
    return bool(p.get("summary") and p.get("weeks") and p.get("mix"))


MIN_PER_TYPE = 2  # 시험에 나온 유형은 최소 이만큼 (원장님 12/22)


def exam_types(st: dict) -> list[str]:
    """이 시험에 나온 유형 중 변형문제로 만들 수 있는 것 (시험 순서 아니고 stats 순서)."""
    return [s["type"] for s in (st or {}).get("types") or [] if s["type"] in VARIANT_MAP]


def ensure_exam_min(mix: list[dict], st: dict) -> list[dict]:
    """시험에 나온 유형은 모두 넣고 최소 MIN_PER_TYPE 문항. 합이 MAX_MIX 를 넘으면 큰 것부터 줄임."""
    out = [dict(m) for m in mix]
    ex = exam_types(st)
    for m in out:
        m["exam"] = m["type"] in ex
        if m["exam"] and m["count"] < MIN_PER_TYPE:
            m["count"] = MIN_PER_TYPE
    for t in ex:
        if not any(m["type"] == t for m in out):
            out.append({"type": t, "count": MIN_PER_TYPE, "why": "시험에 나온 유형 — 감각 유지용 최소 문항", "exam": True})
    while sum(m["count"] for m in out) > MAX_MIX:
        cut = [m for m in out if m["count"] > (MIN_PER_TYPE if m["exam"] else 0)]
        if not cut:
            break
        max(cut, key=lambda m: m["count"])["count"] -= 1
    return [m for m in out if m["count"] > 0]


def variant_counts(mix: list[dict]) -> dict[str, int]:
    """맞춤 문제 구성 → 변형문제 유형별 문항 수 (한 유형이 여러 변형 유형이면 나눔)."""
    out: dict[str, int] = {}
    for m in mix:
        keys = VARIANT_MAP.get(m["type"]) or []
        if not keys:
            continue
        base, extra = divmod(m["count"], len(keys))
        for i, k in enumerate(keys):
            c = base + (1 if i < extra else 0)
            if c:
                out[k] = out.get(k, 0) + c
    return out
