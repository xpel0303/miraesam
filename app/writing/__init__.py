"""라이팅 구조 (원장님 요청 12/14): 영어 지문 → 그 주제에 대한 '내 의견 글'을 쉽게 쓰도록 구조(스캐폴딩)를 미리 줌.
종이 워크시트 PDF로 뽑거나 숙제(kind=writing)로 내고, 학생이 쓴 글은 에세이 첨삭(app/essay)으로 이어짐.
학년에 맞춰 자동: 초등 = 3칸 문장 틀(빈칸 채우기) / 중등 = 4문단 틀 + 연결어 / 고등 = 5문단 개요(주제문만) + 반론.
"""
from ..essay import GRADE_NAME, GRADES  # noqa: F401  (같은 학년 목록)

MAX_CHARS = 5000


def level_of(grade: str) -> str:
    return "elem" if grade.startswith("e") else ("mid" if grade.startswith("m") else "high")


# 이유 나무 칸 수(학년별)
REASONS = {"elem": 2, "mid": 2, "high": 3}

LEVELS = {
    "elem": {"name": "초등", "parts": 3, "words": "60~90", "desc": "문장 틀의 빈칸을 채우며 3덩어리(내 생각 → 이유·예 → 마무리)"},
    "mid": {"name": "중등", "parts": 4, "words": "120~160", "desc": "4문단(처음 → 이유 1 → 이유 2 → 끝) + 문장 시작 표현·연결어"},
    "high": {"name": "고등", "parts": 5, "words": "180~250", "desc": "5문단 개요(주제문만) + 반론·재반박, 근거 중심"},
}

PART_PLAN = {
    "elem": "parts 3개: ① My Opinion (내 생각) ② Reason & Example (이유와 예) ③ Closing (마무리). frames 는 빈칸(______)이 있는 완성 문장 틀 2~3개씩 — 빈칸만 채우면 글이 되게. lines 2~3.",
    "mid": "parts 4개: ① Introduction (주제 소개 + 내 의견) ② Body 1 (이유 1 + 예) ③ Body 2 (이유 2 + 예) ④ Conclusion (의견 다시 + 마무리). frames 는 문장 시작 표현 2~3개씩 (예: 'In my opinion, ______.', 'For example, ______.'). lines 4~5.",
    "high": "parts 5개: ① Introduction (hook + 주제문/thesis) ② Body 1 (근거 1 + 뒷받침) ③ Body 2 (근거 2 + 뒷받침) ④ Counterargument (반론 인정 + 재반박) ⑤ Conclusion (주장 재진술 + 제안). frames 는 주제문 시작 표현 1~2개씩만. lines 5~6.",
}

SYSTEM = """당신은 미래샘 영어연구소의 라이팅 구조 설계 선생님입니다. 영어 지문을 읽고, 학생이 그 지문 주제에 대해 '내 의견 글'을 혼자서도 쓸 수 있도록 구조(스캐폴딩)를 JSON 으로 만듭니다.
- 쓰기 질문은 지문 주제와 바로 이어지고, 찬반이나 내 선택이 분명히 갈리는 열린 질문 하나 (영어 + 우리말).
- 아이디어 뱅크는 양쪽 입장 모두 — 학생이 고를 수 있게. 지문 내용을 근거로 쓸 수 있는 아이디어를 섞기.
- 학년 수준에 맞는 쉬운 영어. 문장 틀은 그대로 이어 쓰면 자연스러운 글이 되게.
- 설명(goal, tip, 우리말 뜻)은 한국어로, 학생에게 말하듯 쉽게.
- 예시 글(model)은 선생님용: 문장 틀을 실제로 써서 완성한 글, 학년 수준 그대로."""


def prompt(passage: str, grade: str, title: str = "", topic: str = "") -> str:
    lv = level_of(grade)
    L = LEVELS[lv]
    return f"""[학생] {GRADE_NAME.get(grade, '중2')} ({L['name']}) · 목표 길이 {L['words']}단어
[지문 제목] {title or '(없음)'}
{f'[선생님이 정한 쓰기 주제] {topic}' if topic else ''}
[영어 지문]
{passage}

아래 JSON 으로 답하세요.
{{
 "topic": {{"q": "쓰기 질문 (영어, 한 문장){' — 선생님이 정한 주제를 그대로 살려서' if topic else ''}", "ko": "우리말 질문"}},
 "points": ["지문 핵심 내용 2~3개 (우리말, 한 줄씩) — 글 쓸 때 근거로 쓸 수 있게"],
 "sides": [{{"label": "Yes · 찬성 (또는 선택 A)", "ideas": [{{"en": "짧은 영어 아이디어", "ko": "뜻"}}, ... 3개]}}, {{"label": "No · 반대 (또는 선택 B)", "ideas": [... 3개]}}],
 "think_qs": [{{"en": "생각을 여는 짧은 질문 (영어, 쉬운 말)", "ko": "우리말"}}, ... 3~4개],   // 정답이 없는 '나'에 대한 질문: 내 경험(Have you ever...?), 내 주변 사람·우리 학교, 상상(What if...?), 반대 입장이라면? — 지문 주제와 바로 이어지게
 "angles": ["이 주제를 여러 쪽에서 볼 수 있는 관점 4~6개 (우리말 2~5자, 예: 돈·비용, 건강, 시간, 친구 관계, 환경, 안전, 성적, 미래 직업)"],
 "counter": {{"en": "내 의견과 반대인 사람이 할 법한 한 문장 (영어)", "ko": "우리말"}},
 "plan_ex": {{"reason": "이유 나무 예시 — 이유 한 줄 (우리말)", "why": "왜 그런지 / 예·경험 (우리말)", "so": "그래서 결국 (우리말)"}},   // 정답지에만 실림
 "vocab": [{{"en": "쓸 만한 단어·표현", "ko": "뜻"}}, ... 8개 (지문에서 4~5개 + 의견 글 표현)],
 "parts": [{{"name": "Introduction", "ko": "처음", "goal": "이 칸에서 할 일 (우리말 한 줄)", "frames": ["문장 틀 ______"], "tip": "쓰기 요령 한 줄", "lines": 4}}],
 "connectors": [{{"en": "First,", "ko": "첫째로"}}, ... 6~8개, 학년 수준],
 "checklist": ["다 쓴 뒤 스스로 점검할 일 4~5개 (우리말)"],
 "model": "예시 글 (영어, 문단 사이 빈 줄, {L['words']}단어)",
 "model_ko": "예시 글 우리말 해석"
}}
{PART_PLAN[lv]}"""


def _s(x, n=300) -> str:
    return " ".join(str(x or "").split())[:n]


def _pairs(x, n) -> list[dict]:
    out = []
    for v in x if isinstance(x, list) else []:
        if isinstance(v, dict) and _s(v.get("en")):
            out.append({"en": _s(v.get("en"), 120), "ko": _s(v.get("ko"), 80)})
    return out[:n]


def clean(raw, grade: str) -> dict:
    d = raw if isinstance(raw, dict) else {}
    lv = level_of(grade)
    t = d.get("topic") if isinstance(d.get("topic"), dict) else {}
    parts = []
    for p in d.get("parts") if isinstance(d.get("parts"), list) else []:
        if not isinstance(p, dict) or not _s(p.get("name")):
            continue
        frames = [f for f in (_s(x, 200) for x in (p.get("frames") or [])) if f][:4]
        try:
            lines = max(2, min(8, int(p.get("lines") or 4)))
        except (TypeError, ValueError):
            lines = 4
        parts.append({"name": _s(p.get("name"), 40), "ko": _s(p.get("ko"), 20), "goal": _s(p.get("goal"), 160),
                      "frames": frames, "tip": _s(p.get("tip"), 160), "lines": lines})
    sides = []
    for sd in d.get("sides") if isinstance(d.get("sides"), list) else []:
        if isinstance(sd, dict) and _pairs(sd.get("ideas"), 4):
            sides.append({"label": _s(sd.get("label"), 40), "ideas": _pairs(sd.get("ideas"), 4)})
    model = "\n\n".join(" ".join(p.split()) for p in str(d.get("model") or "").split("\n\n") if p.strip())[:3000]
    return {"level": lv, "topic": {"q": _s(t.get("q"), 240), "ko": _s(t.get("ko"), 200)},
            "points": [x for x in (_s(v, 200) for v in (d.get("points") or [])) if x][:3],
            "sides": sides[:2], "vocab": _pairs(d.get("vocab"), 10), "parts": parts[:6],
            "connectors": _pairs(d.get("connectors"), 10),
            "checklist": [x for x in (_s(v, 160) for v in (d.get("checklist") or [])) if x][:6],
            "think_qs": _pairs(d.get("think_qs"), 4),
            "angles": [x for x in (_s(v, 12) for v in (d.get("angles") or [])) if x][:6],
            "counter": ({"en": _s((d.get("counter") or {}).get("en"), 200), "ko": _s((d.get("counter") or {}).get("ko"), 200)}
                        if isinstance(d.get("counter"), dict) and _s(d["counter"].get("en")) else None),
            "plan_ex": ({k: _s(d["plan_ex"].get(k), 160) for k in ("reason", "why", "so")}
                        if isinstance(d.get("plan_ex"), dict) and _s(d["plan_ex"].get("reason")) else None),
            "model": model, "model_ko": _s(d.get("model_ko"), 2500)}


def enough(d: dict) -> bool:
    return bool(d.get("topic", {}).get("q") and len(d.get("parts") or []) >= 3 and all(p["frames"] for p in d["parts"]))


def guide_text(d: dict) -> str:
    """첨삭 프롬프트에 넣을 과제 안내 (구조대로 썼는지도 보게)."""
    lines = [f"쓰기 질문: {d['topic']['q']} ({d['topic']['ko']})", "정해 준 구조:"]
    for p in d.get("parts") or []:
        lines.append(f"- {p['name']} ({p['ko']}): {p['goal']}")
    return "\n".join(lines)
