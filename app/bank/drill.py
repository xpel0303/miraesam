"""문법 드릴지: 짧은 문항을 같은 유형끼리 반복해서 한 장에. 이번 단원 + 지난 단원 복습을 섞음."""
import random
import re

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..models import BankQuestion
from . import service

FORMS = {"pick": "괄호 고르기", "fix": "틀린 곳 고치기", "fill": "빈칸 채우기"}
HINT = {"pick": "알맞은 것을 고르세요.", "fix": "밑줄·틀린 부분을 바르게 고쳐 쓰세요.", "fill": "빈칸에 알맞은 말을 쓰세요."}
_PICK = re.compile(r"[\[\(〔]\s*[A-Za-z’'\-, ]{1,28}\s*/\s*[A-Za-z’'\-, /]{1,40}[\]\)〕]")
_FIX = re.compile(r"고쳐|바르게 고|틀린 부분|어색한 부분|오류")
_BLANK = re.compile(r"_{3,}|\(\s*\)|\[\s*\]")


def form_of(d: dict) -> str | None:
    """짧은 주관식 한 문장이면 드릴 형식(pick/fix/fill), 아니면 None."""
    if d["objective"] or d["passage"] or d["choices"]:
        return None
    stem, head, ans = d["stem"].strip(), d["head"].strip(), d["answer"].strip()
    if not stem or len(stem) > 150 or len(head) > 90 or not ans or len(ans) > 40 or "\n" in stem or d["src"] == "확인 필요":
        return None
    if _PICK.search(stem):
        return "pick"
    if _FIX.search(head + " " + stem):
        return "fix"
    if _BLANK.search(stem):
        return "fill"
    return None


def _pool(db: Session, sub_ids: list[str], levels: list[str]) -> dict[str, list[dict]]:
    out = {k: [] for k in FORMS}
    seen = set()
    for sid in sub_ids:
        stmt = select(BankQuestion).where(BankQuestion.sub_id == sid, BankQuestion.review != "del", BankQuestion.src != "확인 필요")
        if levels:
            stmt = stmt.where(BankQuestion.level.in_(levels))
        for q in db.execute(stmt.order_by(func.random()).limit(400)).scalars():
            d = service.display(q)
            f = form_of(d)
            key = re.sub(r"\W+", "", d["stem"])[:60]
            if f and key not in seen:
                seen.add(key)
                out[f].append({**d, "sub": sid})
    return out


def _take(pool: list[dict], n: int, rng: random.Random) -> list[dict]:
    """소분류를 돌아가며 고르게."""
    by: dict[str, list[dict]] = {}
    for d in pool:
        by.setdefault(d["sub"], []).append(d)
    for v in by.values():
        rng.shuffle(v)
    got: list[dict] = []
    while len(got) < n and any(by.values()):
        for v in by.values():
            if v and len(got) < n:
                got.append(v.pop())
    return got


def build(db: Session, cur: list[str], rev: list[str], forms: list[str], total: int = 24, rev_pct: int = 40,
          levels: list[str] | None = None, seed: int | None = None) -> dict:
    """→ {sections: [{form, label, hint, items:[…]}], n, short: 모자란 형식 이름들}"""
    rng = random.Random(seed)
    forms = [f for f in FORMS if f in forms] or list(FORMS)
    rev = [s for s in rev if s not in cur]
    levels = levels or []
    p_cur, p_rev = _pool(db, cur, levels), (_pool(db, rev, levels) if rev else {k: [] for k in FORMS})
    per = [total // len(forms) + (1 if i < total % len(forms) else 0) for i in range(len(forms))]
    sections, short, no = [], [], 0
    for f, want in zip(forms, per):
        n_rev = round(want * rev_pct / 100) if rev else 0
        items = _take(p_rev[f], n_rev, rng)
        items += _take(p_cur[f], want - len(items), rng)
        if len(items) < want:  # 이번 단원이 모자라면 복습에서 더
            used = {i["id"] for i in items}
            items += _take([d for d in p_rev[f] if d["id"] not in used], want - len(items), rng)
        if len(items) < want:
            short.append(FORMS[f])
        rng.shuffle(items)
        for it in items:
            no += 1
            it["no"] = no
        if items:
            sections.append({"form": f, "label": FORMS[f], "hint": HINT[f], "items": items})
    return {"sections": sections, "n": no, "short": short}
