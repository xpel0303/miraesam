"""기출 분석 리포트(카드뉴스 7장 + 한 장 요약): 난이도·1등급 컷·지문 출처·등급을 가른 문항·어휘 수준·학원 모의고사 적중·보완점.

숫자로 셀 수 있는 것(배점·문항 수·적중)은 코드가, 판단(난이도·컷·설명 글)은 Gemini가.
"""
import re

from . import spec

SYSTEM = """당신은 한국 고등학교 영어 내신 시험을 분석하는 입시 전문 강사입니다. 학부모·학생에게 보낼 '기출 분석 카드뉴스' 내용을 씁니다.
- 숫자(배점·문항 번호)는 주어진 자료에 있는 것만 씁니다. 지어내지 않습니다.
- 글은 짧고 단정하게. 한 줄 설명은 30자 안팎, '—' 로 핵심을 이어 씁니다 (예: '원리에 안 맞는 사례 고르기 — 보기가 각각 한 단락').
- 난이도는 지문 길이·외부 지문 비율·서술형 비중·고난도 유형(빈칸·순서·삽입·적용·요약·영어 서술) 수로 판단합니다.
- 1등급 컷은 5등급제(1등급 = 상위 10%) 기준 원점수 범위로 추정합니다. JSON 객체 하나로만 답합니다."""


def _short(t: str, n: int) -> str:
    t = " ".join(str(t or "").split())
    return t if len(t) <= n else t[:n] + "…"


def compact(qs: list[dict]) -> str:
    """시험지를 Gemini에 보낼 만큼 줄임 (같은 지문은 한 번만)."""
    seen, lines = set(), []
    for q in qs:
        lab = q["label"] + ("번" if q["label"].isdigit() else "")
        lines.append(f"[{lab}] {q['kind']} {spec._f(q['points'] or 0)}점 · 유형 {q['type']} · {q['stem']}")
        p = q.get("passage") or ""
        key = p[:80]
        if p and key not in seen:
            seen.add(key)
            lines.append(f"  지문({spec.words(p)}단어): {_short(p, 900)}")
        elif p:
            lines.append("  (위와 같은 지문)")
        if q.get("box"):
            lines.append(f"  <보기> {_short(q['box'], 300)}")
        if q.get("choices"):
            lines.append("  보기: " + " / ".join(_short(c, 60) for c in q["choices"][:5]))
        if q.get("conditions"):
            lines.append(f"  조건: {_short(q['conditions'], 200)}")
    return "\n".join(lines)


_STOP = set("that this with from have they their there which would could about into than then them were been being when what where while also only more most such some other these those your just very many much will shall should must might".split())


def _words(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-z]{4,}", (text or "").lower()) if w not in _STOP}


def exam_passages(qs: list[dict]) -> list[dict]:
    """독해 지문(40단어 이상)마다 {key, labels, types, words}."""
    out: dict[str, dict] = {}
    for q in qs:
        p = q.get("passage") or ""
        if spec.words(p) < 40:
            continue
        k = p[:80]
        d = out.setdefault(k, {"labels": [], "types": [], "words": _words(p), "head": _short(p, 70)})
        d["labels"].append(q["label"])
        d["types"].append(q["type"])
    return list(out.values())


def match_mocks(qs: list[dict], mocks: list) -> dict:
    """실제 시험 지문 ↔ 학원 동형 모의고사 지문 (낱말 겹침으로). → {hit, total, items:[...]}"""
    exam = exam_passages(qs)
    mock_ps = []
    for m in mocks:
        for it in m.items or []:
            if spec.words(it.get("passage") or "") >= 40:
                mock_ps.append({"mock": m.title, "label": it["label"], "type": it.get("type", ""), "words": _words(it["passage"])})
    items, hit = [], 0
    for e in exam:
        best, score = [], 0.0
        for mp in mock_ps:
            if not e["words"] or not mp["words"]:
                continue
            s = len(e["words"] & mp["words"]) / min(len(e["words"]), len(mp["words"]))
            if s >= 0.45:
                best.append(mp)
                score = max(score, s)
        if best:
            hit += 1
            same = sorted({b["type"] for b in best} & set(e["types"]))
            items.append({"exam": e["labels"], "exam_types": e["types"], "head": e["head"],
                          "mock": [f"{b['mock']} {b['label']}{'번' if str(b['label']).isdigit() else ''}({b['type']})" for b in best[:3]],
                          "same_type": same})
    return {"hit": hit, "total": len(exam), "items": items}


def mock_summary(mocks: list) -> str:
    out = []
    for m in mocks:
        its = m.items or []
        mc = [i for i in its if i.get("kind") == "mc"]
        types = {}
        for i in its:
            types[i.get("type", "")] = types.get(i.get("type", ""), 0) + 1
        out.append(f"- {m.title}: 선택형 {len(mc)}문항, 서답형 {len(its) - len(mc)}문항 · 유형 " + ", ".join(f"{k} {v}" for k, v in types.items() if k))
    return "\n".join(out)


def prompt(info: dict, qs: list[dict], st: dict, memo: str, matches: dict | None, mocks_text: str) -> str:
    sa = [q for q in qs if q["kind"] == "sa"]
    pts = sorted({q["points"] for q in qs if q["kind"] == "mc" and q["points"]})
    m_text = ""
    if matches and matches["total"]:
        m_text = f"\n[학원 직전 모의고사와 겹친 지문 — 코드가 셈: {matches['hit']}/{matches['total']}]\n" + "\n".join(
            f"- 실제 {','.join(x['exam'])}번({'/'.join(x['exam_types'])}) ↔ {'; '.join(x['mock'])}" + (f" · 같은 유형 {','.join(x['same_type'])}" if x["same_type"] else "")
            for x in matches["items"]) + f"\n[학원 모의고사 구성]\n{mocks_text}\n"
    return f"""[시험] {info['label']}
[숫자 — 코드가 셈] 선택형 {st['mc']}문항 {spec._f(st['mc_points'])}점, 서답형 {st['sa']}문항 {spec._f(st['sa_points'])}점, 선택형 배점 {spec._f(pts[0]) if pts else '-'}~{spec._f(pts[-1]) if pts else '-'}점, 3점 이상 선택형 {sum(1 for q in qs if q['kind'] == 'mc' and (q['points'] or 0) >= 3)}문항, 독해 지문 {st['passages']}개 평균 {st['avg_words']}단어(최장 {st['max_words']}), 서답형 배점: {', '.join(q['label'] + ' ' + spec._f(q['points'] or 0) + '점' for q in sa)}
[선생님 메모] {memo or '(없음)'}{m_text}
[문항]
{compact(qs)}

아래 JSON 을 채우세요. (적중 자료가 없으면 hits 는 null)
{{
 "headline": ["첫 줄 (예: 교과서는 쉽게,)", "강조할 말 (예: 외부 지문·서술형)", "이어지는 말 (예: 에서)", "마지막 줄 (예: 갈린 시험)"],
 "difficulty": 1~5,  "difficulty_word": "최하|하|중|상|최상",
 "cut": [낮은 점수, 높은 점수],  // 예상 1등급 컷 원점수 (5등급제, 상위 10%)
 "cut_notes": ["컷 근거 한 줄 3개 — 예: '선택형 기준 17·18번 중 1~2개 오답까지가 1등급권', '서답 6번(10점) 부분점수가 최대 변수 — 후하면 +2~3점'"],
 "source": {{"textbook": 교과서 지문 비율(정수 %), "textbook_desc": "교과서 지문 단원 → 주로 나온 유형", "external_desc": "외부 지문 계열 → 주로 나온 유형"}},
 "parts": {{"sa_desc": "서답 구성 한 줄 (예: 단답 2 (7점) · 서술 4 (23점))", "sa_key": "서답 핵심 한 줄 (예: 서답 6번 하나가 10점)"}},
 "killers": [{{"label": "문항 번호 (서답은 '서답6')", "name": "유형 이름 짧게", "desc": "왜 어려운지 한 줄"}}],  // 등급을 가른 문항 4~6개, 어려운 순
 "traps": "함정형 문항 한 줄", "easy": "쉬운 문항 번호들 한 줄",
 "callout": "체감 난이도를 가장 크게 올린 요인 한 문장",
 "vocab_level": 0|1|2,  // 0=고1 교과서, 1=고1 모의고사, 2=고2~고3 모의고사 이상
 "vocab_ext": ["외부 지문의 어려운 학술 어휘 12~18개 (지문에 나온 형태)"], "vocab_ext_note": "한 줄",
 "vocab_text": ["교과서 어휘 문항에 나온 단어 6~10개"], "vocab_text_title": "교과서 어휘 — 어느 문항 (예: 서답 1번 · 23번 영영풀이)", "vocab_text_note": "한 줄",
 "hits": {{"tags": [{{"tag": "같은 유형|핵심 적중|같은 지문", "label": "실제 문항 번호", "text": "한 줄 — 어느 모의고사 몇 번과 어떻게 같은지"}}], "notes": ["적중 구조 한 줄", "그 밖의 적중 한 줄"]}},
 "next": {{"intro": "한 줄 (예: 지문은 다 알았지만, 처음 보는 문제 형식에서 점수가 갈렸어요.)", "rows": [{{"k": "비교 항목", "real": "실제 시험", "ours": "학원 모의고사 (없으면 —)"}}], "plan": ["보강 계획 한 줄 3개"]}}
}}"""


def clean(raw, qs: list[dict], st: dict, matches: dict | None) -> dict:
    raw = raw if isinstance(raw, dict) else {}
    s = lambda v, n=120: _short(v, n)
    by = {q["label"]: q for q in qs}
    def find(lab: str):
        lab = str(lab).replace("번", "").strip()
        if lab in by:
            return by[lab]
        m = re.search(r"서\D*(\d+)", lab)
        return next((q for q in qs if q["kind"] == "sa" and re.search(r"\d+", q["label"]) and m and re.search(r"\d+", q["label"]).group() == m.group(1)), None)
    hl = [s(x, 30) for x in (raw.get("headline") or [])][:4]
    hl += [""] * (4 - len(hl))
    try:
        diff = max(1, min(5, int(raw.get("difficulty") or 3)))
    except (TypeError, ValueError):
        diff = 3
    try:
        cut = sorted(int(float(x)) for x in (raw.get("cut") or [])[:2])
        cut = cut if len(cut) == 2 and 40 <= cut[0] <= cut[1] <= 100 else None
    except (TypeError, ValueError):
        cut = None
    src = raw.get("source") or {}
    try:
        tb = max(0, min(100, int(src.get("textbook"))))
    except (TypeError, ValueError):
        tb = None
    killers = []
    for k in raw.get("killers") or []:
        if not isinstance(k, dict):
            continue
        q = find(k.get("label", ""))
        killers.append({"label": s(k.get("label"), 6).replace("번", ""), "name": s(k.get("name"), 14), "desc": s(k.get("desc"), 46),
                        "points": spec._f(q["points"]) if q and q.get("points") else ""})
    hits = None
    if matches and matches["total"] and matches["hit"] and isinstance(raw.get("hits"), dict):
        h = raw["hits"]
        hits = {"hit": matches["hit"], "total": matches["total"], "pct": round(100 * matches["hit"] / matches["total"]),
                "tags": [{"tag": s(t.get("tag"), 6), "label": s(t.get("label"), 6).replace("번", ""), "text": s(t.get("text"), 60)}
                         for t in (h.get("tags") or []) if isinstance(t, dict)][:4],
                "notes": [s(x, 70) for x in (h.get("notes") or [])][:2]}
    nx = raw.get("next") or {}
    sa = [q for q in qs if q["kind"] == "sa"]
    pts = sorted({q["points"] for q in qs if q["kind"] == "mc" and q["points"]})
    return {
        "headline": hl, "difficulty": diff, "difficulty_word": s(raw.get("difficulty_word"), 3) or "중",
        "cut": cut, "cut_notes": [s(x, 70) for x in (raw.get("cut_notes") or [])][:3],
        "textbook": tb, "external": (100 - tb) if tb is not None else None,
        "textbook_desc": s(src.get("textbook_desc"), 70), "external_desc": s(src.get("external_desc"), 70),
        "sa_desc": s((raw.get("parts") or {}).get("sa_desc"), 40), "sa_key": s((raw.get("parts") or {}).get("sa_key"), 30),
        "killers": killers[:6], "traps": s(raw.get("traps"), 70), "easy": s(raw.get("easy"), 60), "callout": s(raw.get("callout"), 70),
        "vocab_level": raw.get("vocab_level") if raw.get("vocab_level") in (0, 1, 2) else 1,
        "vocab_ext": [s(w, 20) for w in (raw.get("vocab_ext") or [])][:18], "vocab_ext_note": s(raw.get("vocab_ext_note"), 60),
        "vocab_text": [s(w, 20) for w in (raw.get("vocab_text") or [])][:10], "vocab_text_title": s(raw.get("vocab_text_title"), 40),
        "vocab_text_note": s(raw.get("vocab_text_note"), 60),
        "hits": hits,
        "next": {"intro": s(nx.get("intro"), 60), "plan": [s(x, 50) for x in (nx.get("plan") or [])][:3],
                 "rows": [{"k": s(r.get("k"), 10), "real": s(r.get("real"), 24), "ours": s(r.get("ours"), 24) or "—"}
                          for r in (nx.get("rows") or []) if isinstance(r, dict)][:5]},
        # 코드가 센 숫자
        "mc": st["mc"], "sa": st["sa"], "mc_points": spec._f(st["mc_points"]), "sa_points": spec._f(st["sa_points"]),
        "mc_share": round(100 * st["mc_points"] / st["total"]) if st["total"] else 0,
        "pt_range": f"{spec._f(pts[0])}~{spec._f(pts[-1])}" if pts else "",
        "hi_count": sum(1 for q in qs if q["kind"] == "mc" and (q["points"] or 0) >= 3),
        "passages": st["passages"], "avg_words": st["avg_words"],
    }
