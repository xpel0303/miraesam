"""구조 독해 워크시트 (미래샘 3종): 초등 끊어 읽기 / 중등 구조 독해 / 고등 논리 독해.

지문을 코드가 문장으로 나눠 번호(①②…)를 붙이고, Gemini는 번호로만 가리킴 → clean() 이 번호·본문과 맞는지 검사.
원장님 요청(12/8): 스킬 miraesaem-elementary-chunk-reading / middle-structure-reading / high-logic-reading 을 사이트로.
"""
import re

from ..final import split_sentences

MAX_PASSAGES = 20
NUM = "①②③④⑤⑥⑦⑧⑨⑩⑪⑫⑬⑭⑮⑯⑰⑱⑲⑳㉑㉒㉓㉔㉕㉖㉗㉘㉙㉚"

LEVELS = {
    "elem": {"name": "기초 · 끊어 읽기", "who": "", "title": "끊어 읽기 워크시트",
             "desc": "끊어 읽기 표시지 · 주어·동사 찾기 + 확인 질문 · 그림으로 정리하기 · 내 문장 만들기"},
    "mid": {"name": "중급 · 구조 독해", "who": "", "title": "구조 독해 워크시트",
            "desc": "긴 문장 쪼개 읽기 · 글의 뼈대 찾기(고르기) · 지문 도식화 · 문법 한 가지"},
    "high": {"name": "심화 · 논리 독해", "who": "", "title": "논리 독해 워크시트",
             "desc": "글 흐름·논리 단서 · 지문 도식화 · 근거 찾기 + 패러프레이즈 · 한 문장 요약 · 서술형 변환"},
}

CUT_RULES = ["주어가 길면 동사 앞에서 끊어요", "전치사(in, on, to, after…) 앞에서 끊어요", "to + 동사원형 앞에서 끊어요",
             "접속사(and, but, because, when, if) 앞에서 끊어요", "who, which, that 앞에서 끊어요"]

SYSTEM = """당신은 한국 영어학원의 독해 워크시트를 만드는 베테랑 강사입니다(미래샘 영어연구소 양식).
- 지문은 고치지 않습니다. 문장은 [번호]로만 가리킵니다.
- 직독직해는 반드시 영어 순서대로, 앞에서부터 덩어리별로 씁니다(뒤에서 거꾸로 해석 금지). 단어마다 끊지 않습니다.
- 학생용 설명은 짧고 쉬운 우리말로 씁니다. JSON 객체 하나로만 답합니다."""


def numbered(text: str) -> list[str]:
    return split_sentences(text)


def _ns(sents: list[str]) -> str:
    return "\n".join(f"[{i + 1}] {s}" for i, s in enumerate(sents))


def prompt(level: str, text: str) -> str:
    sents = numbered(text)
    head = f"[지문 문장]\n{_ns(sents)}\n\n"
    if level == "elem":
        return head + """초등 끊어 읽기 워크시트입니다. 다음 JSON 을 채우세요.
- 문장 5~8개를 고릅니다. 15단어 이하, 끊는 연습이 되는 문장(전치사구, to부정사, 접속사, 관계사)을 우선. 3~5단어짜리 짧은 문장은 '안 끊어도 되는 문장'으로 1개만(있으면).
- chunks 를 이으면 그 문장과 글자 하나 다르지 않아야 합니다.
{
 "items": [{"n": 문장번호, "chunks": ["My brother", "goes", "to the library", "after school."], "ko": ["내 남동생은", "간다", "도서관에", "방과 후에"],
            "subj": ["주어(문장에 있는 그대로)"], "verbs": ["동사(문장에 있는 그대로)"], "q": "누가?/뭘 했어?/어디서·언제? 중 하나로 확인 질문", "a": "짧은 답",
            "alt": "끊는 자리가 2가지 가능하면 다른 정답을 / 로 (없으면 빈 문자열)", "short": 짧아서 안 끊는 문장이면 true}],
 "map": {"nodes": [{"tag": "누가|언제|어디서|무엇을|왜|처음|가운데|끝|결과", "text": "아주 쉬운 우리말 한 토막 (12자 안팎)", "key": "핵심 영어 낱말 1~2개 (지문 그대로)", "n": 문장번호}],
         "links": ["화살표 이름: 그래서|그런데|왜냐하면|그다음 — 상자 수보다 1개 적게"]},   // 이야기·내용 그림 정리, 상자 3~4개, 글 순서대로
 "mine": [{"n": 문장번호, "src": "덩어리를 / 로 나눈 원래 문장", "ex": ["덩어리 하나만 바꾼 모범 문장 1", "모범 문장 2"]}]   // 2개
}"""
    if level == "mid":
        return head + """중등(중2~3) 구조 독해 워크시트입니다. 아이들이 '쓰기'보다 '고르기·표시하기'로 풀 수 있게, 쉽고 짧게 만듭니다. 다음 JSON 을 채우세요.
{
 "long": [{"n": 번호, "chunks": ["앞에서부터 끊은 덩어리 (이으면 그 문장과 똑같이)"], "ko": ["덩어리마다 짧은 뜻"], "subj": "주어(문장에 있는 그대로)", "verb": "진짜 동사(문장에 있는 그대로)"}],   // 해석을 막는 긴 문장 2개, 덩어리 4~7개
 "topic": {"n": 주제문 번호, "choices": [번호, 번호, 번호], "ko": "주제 한 줄(쉬운 우리말)"},   // choices 에 정답 포함 3개
 "connectors": [{"word": "지문에 있는 연결어", "n": 번호, "role": "반전|예시|결론|추가"}],   // 2~3개 (없으면 빈 배열)
 "refs": [{"word": "지시어(지문 그대로, 예: this belief, it)", "n": 번호, "choices": ["가리키는 말 후보 3개 (지문 표현 그대로)"], "answer": 정답 위치 0|1|2, "ko": "우리말 뜻"}],   // 2개
 "map": {"nodes": [{"tag": "통념|주장|문제|원인|이유|예시|결과|해결|대조|결론", "text": "그 단계 핵심을 짧은 우리말로 (15자 안팎)", "key": "핵심 개념 영어 1~3단어 (지문 그대로)", "n": 문장번호}],
         "links": ["노드 사이 화살표 이름: 반박|이유|예시|그래서|대조|해결 — 노드 수보다 1개 적게"]},   // 지문 도식화: 긴 지문 → 핵심 개념 → 개념 간 관계 → 화살표 흐름, 노드 4~6개, 글 순서대로
 "grammar": [{"n": 번호, "where": "지문 속 해당 부분(그대로)", "name": "문법 이름", "easy": "중학생이 바로 아는 설명 1~2줄 (정답지에만 실림)",
              "pick": "where 와 같은 어구인데 시험 자리를 [정답 / 오답] 으로 바꾼 것 (예: institutions that [lack / lacks] accountability) — 정답·오답 순서는 섞어도 됨",
              "pick_answer": "pick 의 정답 낱말 (where 에 있는 그대로)",
              "hint": "답을 말하지 않고 어디를 보면 되는지만 (예: that 앞에서 꾸밈을 받는 명사를 찾아보세요) — 정답 낱말·'복수형을 써야' 같은 결론 금지",
              "qs": [{"q": "연습 문장, 고를 자리를 [A / B] 로", "answer": "정답 낱말"}]}]   // 1~2개, 내신 단골(수일치·능수동·what/that·-ing/p.p.·to부정사/동명사) 우선
   // qs 는 2개: 1번은 지문과 비슷한 쉬운 것, 2번은 함정(꾸밈말이 끼어 주어와 동사가 멀거나, 앞 명사가 단수/복수 반대이거나, 정답이 지문과 반대쪽)
}"""
    return head + """고등 논리 독해 워크시트입니다. 다음 JSON 을 채우세요.
{
 "topic": {"n": 주제문 번호, "ko": "주제 한 줄", "tr": "주제문 전체를 자연스러운 우리말로 해석 (정답지용)"}, "develop": "통념→반박|문제→해결|주장→근거|비교·대조",
 "clues": [{"kind": "연결어|지시어|a→the|대명사", "expr": "지문 표현 그대로 (n 번 문장에 있는 것)", "n": 번호,
            "to": 이 단서가 이어 주는 앞(또는 뒤) 문장 번호 — n 과 달라야 함,
            "target": "지시어·대명사·a→the 면: to 번 문장 속에서 가리키는 말 (지문 그대로, 1~6단어). 연결어면 빈 문자열",
            "role": "연결어면 역접|인과|예시|첨가|결론|대조 중 하나, 아니면 빈 문자열",
            "link": "왜 이어지는지 한 줄 (정답지 설명, 우리말)"}],   // 4~6개. 답이 하나로 딱 떨어지는 것만 (가리키는 말이 분명하고, 순서·삽입 문제에서 실제로 단서가 되는 것). 연결어 1~2개 + 지시어·대명사·a→the 2~4개
 "summary_q": {"text": "지문 요약문 (A)와 (B) 두 빈칸 포함, 영어", "a": "(A) 정답 단어", "b": "(B) 정답 단어", "basis": [근거 문장 번호],
               "bank": ["워드뱅크 6개: a·b 정답 2개 + 그럴듯한 함정 4개 (품사·형태가 빈칸에 들어갈 수 있는 낱말, 지문 낱말과 반의어·비슷한 말 섞기)"]},
 "para": [{"src": "지문 표현 그대로 (번호)", "dst": "요약문에 글자 그대로 있는 표현 — 단, (A)(B) 빈칸 정답은 빼고"}],
 "para_decoy": "요약문(빈칸 아닌 부분)에 있는 다른 어구 1개 — 위 para 의 어떤 지문 표현과도 짝이 아닌 것 (보기 함정용)",   // para 는 3~5개. 지문 표현이 요약문에서 어떤 말로 바뀌었는지 짝짓기 — dst 는 빈칸이 아닌 요약문 부분에 실제로 있는 어구, 지문 표현과 낱말이 달라야(진짜 바꿔 쓴 말). 새 표현을 지어내지 말 것
 "summary": ["영어 한 문장 요약 모범 1 (15~25단어, 지문 어구 4단어 이상 그대로 쓰지 않기)", "모범 2"],
 "summary_words": ["한 문장 요약에 쓸 수 있는 바꿔 쓴 핵심 낱말·짧은 어구 6~8개 (지문과 다른 말, 모범 답안에 실제로 쓰인 것 위주)"],
 "map": {"nodes": [{"tag": "통념|주장|문제|원인|근거|예시|반론|결과|해결|대조|결론", "text": "그 단계 핵심을 짧은 우리말로 (18자 안팎)", "key": "핵심 개념 영어 (지문 그대로)", "n": 문장번호}],
         "links": ["화살표 이름: 반박|근거|예시|그래서|대조|해결|부연 — 상자 수보다 1개 적게"]},   // 지문 도식화(논리 흐름), 상자 5~7개, 글 순서대로
 "rewrite": [{"n": 번호, "target": "바꿀 부분 (그 문장에 있는 그대로 — 학생지에 밑줄로 표시됨)",
              "ask": "할 일 한 문장, 학교 서술형 말투 (예: 밑줄 친 부분을 because로 시작하는 부사절로 바꿔 문장 전체를 다시 쓰시오.)",
              "conds": ["조건 2~3개, 짧게 (예: because를 쓸 것 / 주어와 동사를 갖출 것 / 시제를 지킬 것)"],
              "answer": "정답 문장 (문장 전체)", "points": "채점 포인트(어순·수일치·동사 형태)"}]
   // 2개. 학교 서술형에 실제로 나오는 바꿔 쓰기만: 분사구문↔부사절, 도치↔원래 어순, 가주어 it, 수동↔능동, 두 문장 합치기(관계사), 강조구문.
   // 조건·할 일에 정답 문장의 표현을 미리 적지 말 것(답이 보이면 안 됨). 학생이 처음 읽어도 무엇을 하라는지 바로 알게 쉬운 우리말로.
}"""


def _norm(t: str) -> str:
    return re.sub(r"[^a-z0-9]", "", (t or "").lower())


def _in(part: str, sent: str) -> bool:
    return bool(part) and _norm(part) in _norm(sent)


CLUE_ROLES = ("역접", "인과", "예시", "첨가", "결론", "대조")


def word_bank(sq: dict, raw) -> list[str]:
    """요약문 (A)(B) 워드뱅크: 정답 2개 + 함정, 같은 말 빼고 abc순 (정답 위치가 안 드러나게)."""
    a, b = str(sq.get("a") or "").strip(), str(sq.get("b") or "").strip()
    words = [str(x).strip() for x in (raw or []) if str(x).strip() and len(str(x)) <= 30]
    seen, out = set(), []
    for w in [a, b] + words:
        if w and w.lower() not in seen:
            seen.add(w.lower())
            out.append(w)
    if len(out) < 4:  # 함정이 없으면 워드뱅크가 정답만 알려 주는 셈이라 빼기
        return []
    return sorted(out[:8], key=str.lower)


def _choice_ok(q, answer) -> bool:
    """[A / B] 자리가 하나 있고 정답이 그 안의 보기 중 하나."""
    m = re.findall(r"\[([^\]/]+)/([^\]]+)\]", str(q or ""))
    return len(m) == 1 and _norm(answer) in (_norm(m[0][0]), _norm(m[0][1]))


def grammar_qs(g: dict) -> list[dict]:
    """옛 자료(q 하나)와 새 자료(qs) 모두."""
    return g.get("qs") or ([{"q": g["q"], "answer": g.get("answer", "")}] if g.get("q") else [])


def summary_filled(sq: dict | None) -> str:
    """요약문 빈칸 (A)(B)에 정답을 넣은 문장."""
    if not sq:
        return ""
    s = re.sub(r"\(A\)\s*_*", f" {sq.get('a', '')} ", sq.get("text") or "")
    return re.sub(r"\(B\)\s*_*", f" {sq.get('b', '')} ", s)


def _words(s) -> set[str]:
    return {w for w in re.findall(r"[a-z]+", str(s or "").lower()) if len(w) > 2}


def good_para(sq: dict | None, para: list[dict]) -> list[dict]:
    """패러프레이즈 짝 고르기 (원장님 12/16·17):
    - '바꿔 쓴 표현'이 학생이 보는 요약문(빈칸은 빈 채로)에 그대로 있어야 — 빈칸 정답과 겹치면 학생이 못 찾음
    - 지문 표현과 거의 같은 말이면 바꿔 쓴 게 아니므로 뺌"""
    if not sq:
        return []
    shown = re.sub(r"\([AB]\)\s*_*", " ", sq.get("text") or "")
    blanks = _words(sq.get("a")) | _words(sq.get("b"))
    out = []
    for p in para or []:
        dst, src = p.get("dst"), re.sub(r"\(\s*\[?\d+\]?\s*\)", "", str(p.get("src") or ""))
        dw, sw = _words(dst), _words(src)
        if not dw or not _in(dst, shown) or dw & blanks:
            continue
        if len(dw & sw) / len(dw) >= 0.6:
            continue  # 거의 그대로 옮긴 말
        out.append(p)
    return out


def para_bank(paras: list[dict], sq: dict | None = None, decoy: str = "") -> list[dict]:
    """짝짓기 보기: 바꿔 쓴 표현(+ 함정 1개)을 abc순으로 섞고 ⓐⓑⓒ… 붙임 → 학생은 기호만 씀."""
    marks = "ⓐⓑⓒⓓⓔⓕⓖ"
    items = [(str(p.get("dst") or ""), i) for i, p in enumerate(paras)]
    shown = re.sub(r"\([AB]\)\s*_*", " ", (sq or {}).get("text") or "")
    if decoy and _in(decoy, shown) and all(_norm(decoy) != _norm(d) for d, _ in items) \
            and not (_words(decoy) & (_words((sq or {}).get("a")) | _words((sq or {}).get("b")))):
        items.append((decoy, -1))
    items.sort(key=lambda x: x[0].lower())
    return [{"mark": marks[j], "dst": d, "row": i} for j, (d, i) in enumerate(items[:len(marks)])]


def _num(x, n: int) -> int | None:
    try:
        x = int(x)
    except (TypeError, ValueError):
        return None
    return x if 1 <= x <= n else None


def _s(v, k=200) -> str:
    return " ".join(str(v or "").split())[:k]


def clean(level: str, raw, text: str) -> dict:
    raw = raw if isinstance(raw, dict) else {}
    sents = numbered(text)
    n = len(sents)
    out = {"sentences": sents, "level": level}
    if level == "elem":
        items = []
        for it in raw.get("items") or []:
            k = _num(it.get("n"), n)
            ch = [_s(c, 120) for c in it.get("chunks") or [] if _s(c)]
            if not k or not ch or _norm("".join(ch)) != _norm(sents[k - 1]):
                continue
            ko = [_s(c, 60) for c in it.get("ko") or []]
            subj = [_s(x, 60) for x in it.get("subj") or [] if _in(x, sents[k - 1])]
            verbs = [_s(x, 40) for x in it.get("verbs") or [] if _in(x, sents[k - 1])]
            items.append({"n": k, "text": sents[k - 1], "chunks": ch, "ko": ko[:len(ch)] if len(ko) >= len(ch) else ko,
                          "subj": subj, "verbs": verbs, "q": _s(it.get("q"), 60), "a": _s(it.get("a"), 60),
                          "alt": _s(it.get("alt"), 160), "short": bool(it.get("short"))})
            if len(items) >= 8:
                break
        out["items"] = items
        out["map"] = clean_map(level, raw, text, n)
        out["mine"] = [{"n": _num(m.get("n"), n), "src": _s(m.get("src"), 200), "ex": [_s(x, 160) for x in (m.get("ex") or [])][:2]}
                       for m in (raw.get("mine") or []) if isinstance(m, dict) and _num(m.get("n"), n)][:3]
        return out
    if level == "mid":
        out["v"] = 2  # 쉬운 판(12/9). v 없는 옛 자료는 옛 틀로 그림
        longs = []
        for l in raw.get("long") or []:
            k = _num(l.get("n"), n)
            ch = [_s(c, 120) for c in l.get("chunks") or [] if _s(c)]
            if not k or len(ch) < 2 or _norm("".join(ch)) != _norm(sents[k - 1]) or not _in(l.get("verb"), sents[k - 1]):
                continue
            ko = [_s(c, 50) for c in l.get("ko") or []]
            longs.append({"n": k, "text": sents[k - 1], "chunks": ch, "ko": (ko + [""] * len(ch))[:len(ch)],
                          "subj": _s(l.get("subj"), 60) if _in(l.get("subj"), sents[k - 1]) else "", "verb": _s(l.get("verb"), 40)})
        out["long"] = longs[:2]
        t = raw.get("topic") or {}
        tn = _num(t.get("n"), n)
        ch = [x for x in dict.fromkeys(_num(c, n) for c in (t.get("choices") or [])) if x and x != tn][:2]
        for x in (1, n, (n + 1) // 2, 2, n - 1):  # 보기가 모자라면 채움
            if len(ch) >= 2:
                break
            if 1 <= x <= n and x != tn and x not in ch:
                ch.append(x)
        out["topic"] = {"n": tn, "choices": sorted(ch + ([tn] if tn else [])), "ko": _s(t.get("ko"), 120)}
        roles = {"반전", "예시", "결론", "추가"}
        out["connectors"] = [{"word": _s(c.get("word"), 30), "n": _num(c.get("n"), n), "role": _s(c.get("role"), 6)}
                             for c in raw.get("connectors") or [] if _num(c.get("n"), n) and _s(c.get("role"), 6) in roles
                             and _in(c.get("word"), sents[_num(c.get("n"), n) - 1])][:3]
        refs = []
        for r in raw.get("refs") or []:
            k = _num(r.get("n"), n)
            cs = [_s(c, 80) for c in r.get("choices") or [] if _s(c)][:3]
            try:
                a = int(r.get("answer"))
            except (TypeError, ValueError):
                continue
            if k and _in(r.get("word"), sents[k - 1]) and len(cs) == 3 and 0 <= a < 3:
                refs.append({"word": _s(r.get("word"), 40), "n": k, "choices": cs, "answer": a, "ko": _s(r.get("ko"), 60)})
        out["refs"] = refs[:2]
        out["map"] = clean_map(level, raw, text, n)
        sm = raw.get("summary") or {}
        bank = [_s(b, 20) for b in sm.get("bank") or [] if _s(b)][:4]
        ok = sm.get("text") and "(A)" in sm["text"] and "(B)" in sm["text"] and _s(sm.get("a")) in bank and _s(sm.get("b")) in bank
        out["summary"] = {"text": _s(sm.get("text"), 160), "a": _s(sm.get("a"), 20), "b": _s(sm.get("b"), 20), "bank": bank} if ok else None
        out["grammar"] = []
        for g in raw.get("grammar") or []:
            k = _num(g.get("n"), n)
            if not k or not _in(g.get("where"), sents[k - 1]):
                continue
            qs = [{"q": _s(x.get("q"), 160), "answer": _s(x.get("answer"), 30)} for x in (g.get("qs") or [])
                  if isinstance(x, dict) and _choice_ok(x.get("q"), x.get("answer"))]
            if not qs and _choice_ok(g.get("q"), g.get("answer")):
                qs = [{"q": _s(g.get("q"), 160), "answer": _s(g.get("answer"), 30)}]
            if not qs:
                continue
            pick, pa = _s(g.get("pick"), 160), _s(g.get("pick_answer"), 30)
            if not (_choice_ok(pick, pa) and _norm(re.sub(r"\[[^\]]*\]", pa, pick)) == _norm(g.get("where"))):
                pick, pa = "", ""
            hint = _s(g.get("hint"), 120)
            if hint and any(_norm(a) and _norm(a) in _norm(hint) for a in [pa] + [x["answer"] for x in qs]):
                hint = ""  # 답이 보이는 힌트는 버림
            out["grammar"].append({"n": k, "where": _s(g.get("where"), 120), "name": _s(g.get("name"), 40), "easy": _s(g.get("easy"), 160),
                                   "pick": pick, "pick_answer": pa, "hint": hint, "qs": qs[:2]})
        out["grammar"] = out["grammar"][:2]
        return out
    t = raw.get("topic") or {}
    out["topic"] = {"n": _num(t.get("n"), n), "ko": _s(t.get("ko"), 120), "tr": _s(t.get("tr"), 300)}
    out["develop"] = _s(raw.get("develop"), 20)
    clues = []
    for c in raw.get("clues") or []:
        k = _num(c.get("n"), n)
        if not k or not _in(c.get("expr"), sents[k - 1]):
            continue
        kind = _s(c.get("kind"), 10)
        to = _num(c.get("to"), n)
        role = _s(c.get("role"), 6) if _s(c.get("role"), 6) in CLUE_ROLES else ""
        target = _s(c.get("target"), 60)
        if not to or to == k:
            continue  # 어디와 이어지는지 분명하지 않으면 버림
        if kind == "연결어":
            if not role:
                continue
            target = ""
        elif not (target and _in(target, sents[to - 1])):
            continue  # 가리키는 말이 그 문장에 없으면 버림
        clues.append({"kind": kind, "expr": _s(c.get("expr"), 60), "n": k, "to": to, "target": target, "role": role,
                      "link": _s(c.get("link"), 140)})
    out["clues"] = clues[:6]
    sq = raw.get("summary_q") or {}
    out["summary_q"] = {"text": _s(sq.get("text"), 300), "a": _s(sq.get("a"), 30), "b": _s(sq.get("b"), 30),
                        "basis": [x for x in (_num(b, n) for b in (sq.get("basis") or [])) if x]} if sq.get("text") else None
    if out["summary_q"]:
        out["summary_q"]["bank"] = word_bank(out["summary_q"], sq.get("bank"))
    out["summary_words"] = list(dict.fromkeys(x for x in (_s(v, 40) for v in (raw.get("summary_words") or [])) if x))[:8]
    out["para_decoy"] = _s(raw.get("para_decoy"), 80)
    out["para"] = good_para(out["summary_q"], [{"src": _s(p.get("src"), 140), "dst": _s(p.get("dst"), 140)} for p in raw.get("para") or [] if p.get("src")])[:5]
    out["summary"] = [_s(x, 300) for x in raw.get("summary") or []][:2]
    out["map"] = clean_map(level, raw, text, n)
    rws = []
    for r in raw.get("rewrite") or []:
        k = _num(r.get("n"), n)
        if not k or not r.get("answer"):
            continue
        ans, conds = _s(r.get("answer"), 300), [_s(c, 80) for c in (r.get("conds") or []) if _s(c)][:3]
        shown = " ".join([_s(r.get("ask"), 160)] + conds)
        g4 = lambda ws: {" ".join(ws[i:i + 4]) for i in range(len(ws) - 3)}
        new4 = g4(re.findall(r"[a-z']+", ans.lower())) - g4(re.findall(r"[a-z']+", sents[k - 1].lower()))
        if any(g in " ".join(re.findall(r"[a-z']+", shown.lower())) for g in new4):  # 조건에 답(원문에 없는 4단어 이상)이 보이면 버림
            continue
        tg = _s(r.get("target"), 200)
        rws.append({"n": k, "src": sents[k - 1], "target": tg if _in(tg, sents[k - 1]) and tg.lower() in sents[k - 1].lower() else "",
                    "ask": _s(r.get("ask"), 160), "conds": conds, "task": _s(r.get("task"), 160), "answer": ans, "points": _s(r.get("points"), 200)})
    out["rewrite"] = rws[:2]
    return out


MAP_MAX = {"elem": 4, "mid": 6, "high": 7}


def clean_map(level: str, raw, text: str, n: int) -> dict | None:
    """지문 도식화: 상자(tag·text·key·n) + 화살표 이름. 학생용은 첫 상자만 보여 주고 나머지는 다 빈 칸 (원장님 12/9)."""
    mp = raw.get("map") if isinstance(raw, dict) else None
    mp = mp if isinstance(mp, dict) else {}
    nodes = [{"tag": _s(x.get("tag"), 5), "text": _s(x.get("text"), 32), "key": _s(x.get("key"), 30) if _in(x.get("key"), text) else "",
              "n": _num(x.get("n"), n)} for x in mp.get("nodes") or [] if isinstance(x, dict) and _s(x.get("text"))][:MAP_MAX.get(level, 6)]
    if len(nodes) < 3:
        return None
    links = [_s(x, 6) for x in mp.get("links") or []][:len(nodes) - 1]
    links += [""] * (len(nodes) - 1 - len(links))
    blank = list(range(1, len(nodes)))
    return {"nodes": nodes, "links": links, "blank": blank, "bank": sorted(nodes[i]["text"] for i in blank)}  # 보기는 가나다순 (순서 힌트 안 주게)


def enough(d: dict) -> bool:
    lv = d.get("level")
    if lv == "elem":
        return len(d.get("items") or []) >= 4
    if lv == "mid":
        return len(d.get("long") or []) >= 1 and len(d.get("grammar") or []) >= 1 and bool(d.get("topic", {}).get("n"))
    return len(d.get("clues") or []) >= 3 and bool(d.get("summary_q")) and len(d.get("rewrite") or []) >= 1


def underline(text: str, part: str) -> str:
    """학생지: 바꿀 부분에 밑줄."""
    from markupsafe import escape
    t, p = str(escape(text)), str(escape(part or ""))
    if p and p.lower() in t.lower():
        i = t.lower().index(p.lower())
        return t[:i] + '<span class="un">' + t[i:i + len(p)] + "</span>" + t[i + len(p):]
    return t


def mark(text: str, subj: list[str], verbs: list[str], mods: list[str] | None = None) -> str:
    """정답지용: 주어 밑줄, 동사 동그라미, 수식어 ( ). HTML 문자열."""
    from markupsafe import escape
    t = str(escape(text))
    for m in mods or []:
        m = str(escape(m))
        if m in t:
            t = t.replace(m, f'<span class="pr">({m})</span>', 1)
    for v in verbs:
        v = str(escape(v))
        t = re.sub(rf"(?<![\w>])({re.escape(v)})(?![\w<])", r'<span class="vb">\1</span>', t, count=1)
    for s in subj:
        s = str(escape(s))
        t = re.sub(rf"(?<![\w>])({re.escape(s)})(?![\w])", r'<span class="sj">\1</span>', t, count=1)
    return t
