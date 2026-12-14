"""에세이 첨삭 (원장님 요청 12/14, 인스타 'Worksheet Studio 에세이 피드백' 참고).

손글씨 에세이 사진(또는 타이핑한 글) → AI가 한 줄씩 받아쓰기 → 첨삭(잘한 점·보완할 점, 질문으로 생각 넓히기,
Teacher's Markup, 루브릭, 2차 수정 체크리스트) → PDF.
글자는 학생이 쓴 그대로(틀린 것도) 받아쓰고, 첨삭의 orig 는 그 글 속 글자와 똑같아야 해서 코드가 확인함.
"""
import re

GRADES = [("e3", "초3"), ("e4", "초4"), ("e5", "초5"), ("e6", "초6"), ("m1", "중1"), ("m2", "중2"), ("m3", "중3"),
          ("h1", "고1"), ("h2", "고2"), ("h3", "고3")]
GRADE_NAME = dict(GRADES)
LANGS = {"ko": "한국어", "en": "English", "both": "한국어 + 영어"}
SECTIONS = [("photo", "원본 사진"), ("final", "총평 (Final Comment)"), ("sw", "잘한 점 · 보완할 점"),
            ("markup", "Teacher's Markup (문장별 첨삭)"), ("rubric", "루브릭 평가"), ("check", "2차 수정 체크리스트")]
SECTION_KEYS = [k for k, _ in SECTIONS]
MAX_PHOTOS = 4
MAX_CHARS = 6000

LEVELS = ["Beginning", "Developing", "Proficient", "Excellent"]
LEVELS_KO = ["시작 단계", "발전 중", "잘함", "아주 잘함"]
CRITERIA = ["내용 (주제·생각)", "구성 (흐름·연결)", "근거 · 예시", "문법", "어휘", "문장 다양성"]
TYPES = {"grammar": "문법", "spelling": "철자", "word": "어휘", "style": "표현", "content": "생각 넓히기", "punct": "문장부호"}

OCR_SYSTEM = """당신은 학생이 손으로 쓴 영어 에세이를 한 줄씩 받아쓰는 사람입니다.
- 학생이 쓴 글자를 그대로 옮깁니다. 철자·문법이 틀려도 절대 고치지 마세요 (첨삭은 나중에 따로 합니다).
- 줄을 그어 지운 글자는 빼고, 끼워 넣은 글자(^ 표시 등)는 그 자리에 넣습니다.
- 줄 끝에서 끊긴 낱말은 이어 붙이고, 문단이 바뀔 때만 빈 줄을 넣습니다.
- 도저히 읽을 수 없는 낱말은 [?] 로 적습니다.
- 워크시트(인쇄된 종이)에 쓴 경우: 인쇄된 안내·질문·아이디어·단어 목록은 빼고, 학생이 쓰기 줄에 쓴 글만 옮깁니다.
  학생이 인쇄된 문장 틀(예: "In my opinion, ______ because ______.")의 빈칸을 채웠으면 틀 글자와 채운 글자를 이어 완성된 문장으로 적습니다.
- 맨 위에 제목이 있으면 title 에, 없으면 빈 문자열.
- 종이에 학생 이름(이름 칸 등)이 손으로 적혀 있으면 name 에, 없으면 빈 문자열.
JSON 으로만 답합니다: {"name": "...", "title": "...", "text": "..."}"""

SYSTEM = """당신은 미래샘 영어연구소의 영어 에세이 첨삭 선생님입니다. 학생의 영어 글을 읽고, 학생이 다음 글을 더 잘 쓰도록 돕는 첨삭을 JSON 으로 씁니다.
원칙
- 먼저 잘한 점을 구체적으로 칭찬하고(학생 글의 표현을 직접 인용), 그다음 보완할 점을 알려 줍니다.
- 틀린 곳만 고치는 게 아니라, 질문으로 생각을 넓혀 줍니다 (예: "두바이 사람들이 정말 그렇게 생각할까? 근거가 될 사실을 하나 찾아볼까?").
- 학년 수준에 맞게: 초등은 아주 쉬운 말과 핵심 2~3가지만, 중등은 문법·연결어 중심, 고등은 논리·근거·어휘 수준까지.
- 학생 글을 통째로 다시 쓰지 않습니다. 고치는 곳은 꼭 필요한 만큼만 (짧은 부분 단위).
- 말투: 따뜻하고 구체적으로, 학생에게 직접 말하듯 ('~했네!', '~해 보자').
markup 규칙 (가장 중요)
- orig 는 학생 글 속 글자와 한 글자도 다르지 않게 그대로 복사합니다 (대소문자·띄어쓰기·문장부호까지). 1~8단어 정도의 짧은 부분.
- 글에 나오는 순서대로, 서로 겹치지 않게.
- fix 는 고친 표현. type 이 content(생각 넓히기 질문)면 fix 는 빈 문자열이어도 됩니다.
- note 는 왜 고치는지 한 줄 (규칙 이름 + 쉬운 설명), content 면 학생에게 던지는 질문.
- type: grammar(문법) / spelling(철자) / word(어휘 선택) / style(더 자연스러운 표현) / punct(문장부호) / content(생각 넓히기 질문)."""


def prompt(text: str, *, grade: str, lang: str, topic: str = "", title: str = "", guide: str = "") -> str:
    g = GRADE_NAME.get(grade, "중2")
    lang_rule = {"ko": "설명은 모두 한국어로.", "en": "Write all explanations in simple English.",
                 "both": "설명은 한국어로 쓰고, 핵심 용어·고친 표현은 영어를 함께."}.get(lang, "설명은 모두 한국어로.")
    n_mark = "8~15" if grade.startswith("e") else ("12~22" if grade.startswith("m") else "15~28")
    return f"""[학생] {g} · 설명 언어: {LANGS.get(lang, '한국어')} — {lang_rule}
[글 주제/과제] {topic or title or '(주어지지 않음 — 글에서 짐작)'}
{('[미리 준 글 구조 — 이 구조대로 썼는지도 봐 주세요 (빠진 칸이 있으면 보완할 점·체크리스트에)]' + chr(10) + guide) if guide else ''}

[학생 글]
{text}

아래 JSON 으로 답하세요.
{{
 "title": "글 제목 (학생이 쓴 제목이 있으면 그대로, 없으면 짧게 붙이기)",
 "summary": "이 글을 한 줄로 (학생이 하고 싶은 말)",
 "final_comment": "총평 3~4문장: 잘한 점 → 가장 중요한 보완점 1가지 → 응원",
 "strengths": ["잘한 점 2~3개 — 학생 표현을 \\"따옴표\\"로 인용하며 왜 좋은지"],
 "improve": ["보완할 점 2~3개 — 무엇을, 어떻게 바꾸면 좋은지 구체적으로"],
 "questions": ["생각을 넓히는 질문 2개 — 다음 글에서 더 쓸 거리"],
 "markup": [{{"orig": "학생 글 그대로", "fix": "고친 표현", "type": "grammar", "note": "한 줄 설명"}}],
 "rubric": [{{"name": "{CRITERIA[0]}", "level": 1~4 (1 {LEVELS[0]} · 2 {LEVELS[1]} · 3 {LEVELS[2]} · 4 {LEVELS[3]}), "evidence": "글에서 근거 (짧게 인용)", "next": "다음 단계로 가려면"}}, ... 기준 6개: {', '.join(CRITERIA)}],
 "checklist": ["2차 수정 때 스스로 점검할 일 4~5개 — 이 글에 꼭 맞게 (예: '두 번째 문단에 근거 문장 하나 더 쓰기')"]
}}
markup 은 {n_mark}개쯤. 문법·철자처럼 분명히 틀린 것은 빠짐없이, 그 밖에 content 질문 2~3개를 섞으세요. 학년({g})에 맞는 기준으로 평가하세요."""


def _s(x, n=600) -> str:
    return " ".join(str(x or "").split())[:n]


def _list(x, n=5, m=400) -> list[str]:
    return [t for t in (_s(v, m) for v in (x if isinstance(x, list) else [])) if t][:n]


def clean_text(text: str) -> str:
    """받아쓴 글: 문단(빈 줄)은 살리고 줄 안 공백은 하나로."""
    paras = [" ".join(p.split()) for p in re.split(r"\n\s*\n", str(text or "").replace("\r", ""))]
    return "\n\n".join(p for p in paras if p)[:MAX_CHARS]


def clean(raw, text: str) -> dict:
    d = raw if isinstance(raw, dict) else {}
    marks, cur = [], 0
    for m in (d.get("markup") if isinstance(d.get("markup"), list) else []):
        if not isinstance(m, dict):
            continue
        orig = str(m.get("orig") or "").strip()
        typ = m.get("type") if m.get("type") in TYPES else "grammar"
        fix, note = _s(m.get("fix"), 200), _s(m.get("note"), 300)
        if not orig or (not fix and typ != "content") or not note or fix == orig:
            continue
        pos = text.find(orig, cur)
        if pos < 0:  # 순서가 어긋났으면 처음부터 (겹치면 아래에서 버림)
            pos = text.find(orig)
        if pos < 0:
            continue
        marks.append({"pos": pos, "end": pos + len(orig), "orig": orig, "fix": fix, "type": typ, "note": note})
        cur = pos + len(orig)
    marks.sort(key=lambda m: m["pos"])
    kept, last = [], -1
    for m in marks:
        if m["pos"] >= last:
            kept.append(m)
            last = m["end"]
    rubric = []
    got = {str(r.get("name", "")).split(" ")[0]: r for r in (d.get("rubric") or []) if isinstance(r, dict)}
    for name in CRITERIA:
        r = got.get(name.split(" ")[0]) or {}
        try:
            lv = max(1, min(4, int(r.get("level") or 0)))
        except (TypeError, ValueError):
            lv = 0
        if lv:
            rubric.append({"name": name, "level": lv, "evidence": _s(r.get("evidence"), 200), "next": _s(r.get("next"), 200)})
    return {"title": _s(d.get("title"), 120), "summary": _s(d.get("summary"), 300), "final_comment": _s(d.get("final_comment"), 900),
            "strengths": _list(d.get("strengths"), 3), "improve": _list(d.get("improve"), 3), "questions": _list(d.get("questions"), 3),
            "markup": kept, "rubric": rubric, "checklist": _list(d.get("checklist"), 6, 200)}


def enough(d: dict) -> bool:
    return bool(d.get("final_comment") and d.get("strengths") and len(d.get("rubric") or []) >= 4)


def segments(text: str, marks: list[dict]) -> list[list[dict]]:
    """글을 문단별 조각으로: [{"t": 글자}] 또는 [{"m": 첨삭, "n": 번호}]. 문단 경계를 넘는 첨삭은 그 문단에서 끊지 않고 통째로."""
    out, para, i, n = [], [], 0, 0

    def push(t):
        nonlocal para
        bits = t.split("\n\n")
        for k, b in enumerate(bits):
            if k:
                out.append(para)
                para = []
            if b:
                para.append({"t": b})

    for m in marks:
        if m["pos"] < i:
            continue
        push(text[i:m["pos"]])
        n += 1
        para.append({"m": m, "n": n})
        i = m["end"]
    push(text[i:])
    out.append(para)
    return [p for p in out if p]


def counts(d: dict) -> dict:
    c = {}
    for m in d.get("markup") or []:
        c[m["type"]] = c.get(m["type"], 0) + 1
    return c
