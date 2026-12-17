"""학습관리 공통: 날짜, 반 기록 + 학생 기록 합치기, 알림 문구."""
import secrets
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from .models import CareBook, CareBookUse, CareClassDay, CarePhoto, CarePhotoStudent, CareRecord, Student

KST = ZoneInfo("Asia/Seoul")
ATTEND = {"출": "출석", "지": "지각", "결": "결석"}
HW = {"O": "완료", "△": "일부", "X": "안 함"}
WEEK = "월화수목금토일"


def today() -> date:
    return datetime.now(KST).date()


def parse_day(text: str | None) -> date:
    try:
        return date.fromisoformat((text or "").strip())
    except ValueError:
        return today()


def day_label(d: date) -> str:
    return f"{d.month}월 {d.day}일({WEEK[d.weekday()]})"


def num(text) -> float | None:
    try:
        v = float(str(text).strip().replace("점", ""))
    except (TypeError, ValueError):
        return None
    return v


def fmt_num(v: float | None) -> str:
    if v is None:
        return ""
    return str(int(v)) if float(v).is_integer() else f"{v:g}"


def ensure_token(db: Session, s: Student) -> str:
    if not s.parent_token:
        tok = secrets.token_urlsafe(9)
        while db.execute(select(Student.id).where(Student.parent_token == tok)).first():
            tok = secrets.token_urlsafe(9)
        s.parent_token = tok
        db.commit()
    return s.parent_token


def siblings(db: Session, s: Student) -> list[Student]:
    """형제로 묶인 학생들 (자기 포함, 이름순). 안 묶였으면 [s]."""
    if not s.family:
        return [s]
    rows = list(db.execute(select(Student).where(Student.academy_id == s.academy_id, Student.family == s.family,
                                                 Student.active.is_(True)).order_by(Student.name, Student.id)).scalars())
    return rows if s in rows else [s, *rows]


def share_subs(db: Session, kids: list[Student]) -> None:
    """형제 중 한 명에 알림을 켠 휴대폰을 나머지 형제에게도 연결."""
    from .models import ParentPushSub
    if len(kids) < 2:
        return
    ids = [k.id for k in kids]
    subs = list(db.execute(select(ParentPushSub).where(ParentPushSub.student_id.in_(ids))).scalars())
    have = {(x.student_id, x.endpoint) for x in subs}
    for x in subs:
        for k in kids:
            if (k.id, x.endpoint) not in have:
                have.add((k.id, x.endpoint))
                db.add(ParentPushSub(academy_id=k.academy_id, student_id=k.id, endpoint=x.endpoint, p256dh=x.p256dh,
                                     auth=x.auth, device=x.device, fails=0))
    db.commit()


def merged(rec: CareRecord, cd: CareClassDay | None) -> dict:
    """학생 기록 + 반 기록 → 학부모에게 보일 하루 내용."""
    total = (cd.test_total if cd and cd.test_total else None) or 100
    test_name = (cd.test_name if cd else "") or ""
    score = rec.score
    return {
        "day": rec.day,
        "label": day_label(rec.day),
        "attend": rec.attend,
        "attend_text": ATTEND.get(rec.attend, ""),
        "hw": rec.hw,
        "hw_text": HW.get(rec.hw, ""),
        "hw_name": (cd.hw_name if cd else "") or "",
        "test_name": test_name or ("시험" if score is not None else ""),
        "score": score,
        "total": total,
        "pct": round(100 * score / total) if score is not None and total else None,
        "progress": (" / ".join(x for x in ((cd.progress if cd else ""), rec.progress) if x) if rec.prog_items  # 개인 교재 진도는 반 진도에 더해서
                     else rec.progress or (cd.progress if cd else "") or ""),
        "next_hw": rec.next_hw or (cd.next_hw if cd else "") or "",
        "note": (cd.note if cd else "") or "",
        "comment": rec.comment or "",
        "items": _merge_items(rec.prog_items or [], (cd.prog_items or []) if cd else []),
        "class_id": rec.class_id,
        "updated_at": rec.updated_at,
    }


def _merge_items(own: list, cls: list) -> list:
    """학생 개인 진도 + 반 진도 (같은 교재는 학생 것이 우선)."""
    books = {it.get("b") for it in own}
    return list(own) + [it for it in cls if it.get("b") not in books]


def records_for(db: Session, student_id: int, since: date | None = None, limit: int = 60, until: date | None = None) -> list[dict]:
    q = select(CareRecord).where(CareRecord.student_id == student_id)
    if since:
        q = q.where(CareRecord.day >= since)
    if until:
        q = q.where(CareRecord.day <= until)
    recs = list(db.execute(q.order_by(CareRecord.day.desc()).limit(limit)).scalars())
    keys = {(r.class_id, r.day) for r in recs if r.class_id}
    cds = {}
    if keys:
        for cd in db.execute(select(CareClassDay).where(CareClassDay.class_id.in_({k[0] for k in keys}),
                                                        CareClassDay.day.in_({k[1] for k in keys}))).scalars():
            cds[(cd.class_id, cd.day)] = cd
    return [merged(r, cds.get((r.class_id, r.day))) for r in recs]


def hw_result_line(t: dict, r) -> str:
    """온라인 숙제 결과 한 줄 (학부모 알림·화면)."""
    st = r.stages or {}
    if t.get("kind") in ("check", "writing"):
        return "완료" if r.done else "하는 중"
    if t.get("retry") and r.attempts:
        miss = len(r.detail or [])
        if r.done:
            return f"첫 시험 {r.best}점" + (f" · 틀린 {miss}개는 다시 풀어 모두 맞혔어요" if miss else " · 한 번에 다 맞혔어요")
        return f"첫 시험 {r.best}점 · 틀린 단어 {len(st.get('left') or [])}개 다시 푸는 중"
    if r.attempts:
        return f"{r.best}점" + (" 통과" if r.done else f" (통과 {t.get('pass') or 0}점, 다시 도전 중)")
    return "완료" if r.done else "아직"


def homework_for_parent(db: Session, s: Student, limit: int = 8) -> list[dict]:
    """학부모 화면: 학생이 온라인으로 한 숙제·단어 시험 (최근 것부터)."""
    from .models import Homework, HomeworkResult
    rows = db.execute(select(HomeworkResult, Homework).join(Homework, Homework.id == HomeworkResult.homework_id)
                      .where(HomeworkResult.student_id == s.id, Homework.active.is_(True),
                             or_(HomeworkResult.attempts > 0, HomeworkResult.done.is_(True)))
                      .order_by(HomeworkResult.updated_at.desc()).limit(limit)).all()
    out = []
    seen = set()
    for r, h in rows:
        tasks = h.tasks or []
        t = tasks[r.task] if r.task < len(tasks) else {}
        seen.add((h.id, r.task))
        out.append({"title": t.get("title") or h.title, "line": hw_result_line(t, r), "done": r.done, "late": r.late,
                    "at": r.updated_at})
    # 아직 시작 안 한 숙제 (마감이 안 지났거나 1주 안에 지난 것) — 알림 눌러 들어왔을 때 보이게
    from .homework.spec import for_student
    from .models import HomeworkClass
    if s.class_id:
        cut = (datetime.now(KST).date() - timedelta(days=7)).isoformat()
        hws = db.execute(select(Homework).join(HomeworkClass, HomeworkClass.homework_id == Homework.id)
                         .where(HomeworkClass.class_id == s.class_id, Homework.active.is_(True)).order_by(Homework.id.desc()).limit(20)).scalars()
        todo = []
        for h in hws:
            if not for_student(h, s.id) or (h.due and h.due < cut):
                continue
            for i, t in enumerate(h.tasks or []):
                if (h.id, i) not in seen:
                    due = f" · 마감 {int(h.due[5:7])}/{int(h.due[8:10])}" if h.due and len(h.due) == 10 else ""
                    todo.append({"title": t.get("title") or h.title, "line": "아직 안 했어요" + due, "done": False, "late": False,
                                 "at": h.created_at, "todo": True})
        out = todo[:6] + out
    return out


def push_text(name: str, m: dict) -> tuple[str, str]:
    """알림 제목·본문 (휴대폰 알림창에 보이는 글)."""
    parts = []
    if m["attend_text"]:
        parts.append(m["attend_text"])
    if m["hw_text"]:
        parts.append(f"숙제{(' ' + m['hw_name']) if m['hw_name'] else ''} {m['hw_text']}")
    if m["score"] is not None:
        parts.append(f"{m['test_name']} {fmt_num(m['score'])}/{fmt_num(m['total'])}")
    body = " · ".join(parts)
    if m["progress"]:
        body += ("\n" if body else "") + f"진도: {m['progress']}"
    if m["comment"]:
        body += ("\n" if body else "") + m["comment"]
    return f"{name} · {m['label']} 수업 기록", (body or "오늘 수업 기록이 올라왔어요.")[:240]


# ── 교재 진도 ────────────────────────────────────────────────────────────────


def clean_items(raw, book_ids: set[int]) -> list[dict]:
    """화면에서 온 진도 목록(JSON)을 검사해 저장할 모양으로."""
    import json
    try:
        data = json.loads(raw) if isinstance(raw, str) else (raw or [])
    except ValueError:
        return []
    out = []
    for it in data if isinstance(data, list) else []:
        try:
            b = int(it.get("b"))
        except (TypeError, ValueError, AttributeError):
            continue
        if b not in book_ids:
            continue
        u = sorted({int(x) for x in (it.get("u") or []) if str(x).lstrip("-").isdigit() and int(x) >= 0})[:200]
        pg = it.get("p") or None
        if pg:
            try:
                a, z = int(pg[0]), int(pg[1] if len(pg) > 1 and str(pg[1]).strip() else pg[0])
                pg = [min(a, z), max(a, z)]
            except (TypeError, ValueError, IndexError):
                pg = None
        if u or pg:
            out.append({"b": b, "u": u, "p": pg})
    return out


def item_label(it: dict, books: dict) -> str:
    b = books.get(it["b"])
    if b is None:
        return ""
    parts = []
    if it.get("u"):
        names = [b.units[i] for i in it["u"] if i < len(b.units or [])]
        parts.append(", ".join(names))
    if it.get("p"):
        a, z = it["p"]
        parts.append(f"p.{a}" + (f"~{z}" if z != a else ""))
    return f"{b.title} {' '.join(parts)}".strip()


def books_for_class(db: Session, academy_id: int, class_id: int, student_ids: list[int]) -> tuple[list[CareBook], dict[int, list[int]]]:
    """반에 연결된 교재 + 학생 개인 교재. (교재 목록, 학생id → 개인 교재 id 목록)"""
    uses = list(db.execute(select(CareBookUse).where(CareBookUse.academy_id == academy_id, CareBookUse.done.is_(False),
                                                     (CareBookUse.class_id == class_id) | (CareBookUse.student_id.in_(student_ids or [0])))).scalars())
    ids = {u.book_id for u in uses}
    books = list(db.execute(select(CareBook).where(CareBook.id.in_(ids or {0}), CareBook.active.is_(True)).order_by(CareBook.title)).scalars())
    personal: dict[int, list[int]] = {}
    for u in uses:
        if u.student_id:
            personal.setdefault(u.student_id, []).append(u.book_id)
    return books, personal


def covered(db: Session, class_id: int, book_ids: list[int]) -> dict[int, dict]:
    """반에서 지금까지 나간 단원·쪽 (교재id → {"u": [단원], "p": 마지막 쪽}). 학생 개인 진도도 포함."""
    out: dict[int, dict] = {b: {"u": set(), "p": 0} for b in book_ids}
    rows = [cd.prog_items for cd in db.execute(select(CareClassDay).where(CareClassDay.class_id == class_id)).scalars()]
    rows += [r.prog_items for r in db.execute(select(CareRecord).where(CareRecord.class_id == class_id)).scalars() if r.prog_items]
    for items in rows:
        for it in items or []:
            if it.get("b") in out:
                out[it["b"]]["u"].update(it.get("u") or [])
                if it.get("p"):
                    out[it["b"]]["p"] = max(out[it["b"]]["p"], it["p"][1])
    return {b: {"u": sorted(v["u"]), "p": v["p"]} for b, v in out.items()}


# ── 사진 ─────────────────────────────────────────────────────────────────────


def process_photo(data: bytes) -> tuple[bytes, bytes, int, int]:
    """휴대폰 사진 → (긴 변 1600 JPEG, 긴 변 480 썸네일, 가로, 세로). 큰 사진도 메모리를 적게 쓰도록 draft 로 먼저 줄여 읽음."""
    import io

    from PIL import Image, ImageOps

    im = Image.open(io.BytesIO(data))
    if im.format == "JPEG":
        im.draft("RGB", (1600, 1600))
    im = ImageOps.exif_transpose(im)
    if im.mode not in ("RGB", "L"):
        bg = Image.new("RGB", im.size, "white")
        bg.paste(im, mask=im.convert("RGBA").split()[-1])
        im = bg
    im = im.convert("RGB")
    im.thumbnail((1600, 1600), Image.LANCZOS)
    big = io.BytesIO()
    im.save(big, "JPEG", quality=82, optimize=True, progressive=True)
    w, h = im.size
    im.thumbnail((480, 480), Image.LANCZOS)
    small = io.BytesIO()
    im.save(small, "JPEG", quality=75, optimize=True)
    return big.getvalue(), small.getvalue(), w, h


def photos_for(db: Session, student_id: int, start: date | None = None, end: date | None = None, limit: int = 60) -> list[CarePhoto]:
    q = (select(CarePhoto).join(CarePhotoStudent, CarePhotoStudent.photo_id == CarePhoto.id)
         .where(CarePhotoStudent.student_id == student_id, CarePhoto.day.is_not(None)))
    if start:
        q = q.where(CarePhoto.day >= start)
    if end:
        q = q.where(CarePhoto.day <= end)
    return list(db.execute(q.order_by(CarePhoto.day.desc(), CarePhoto.id.desc()).limit(limit)).scalars())


# ── 기간 리포트 ──────────────────────────────────────────────────────────────


def report_data(db: Session, s: Student, start: date, end: date) -> dict:
    recs = list(reversed(records_for(db, s.id, since=start, until=end, limit=400)))  # 오래된 날부터
    att = {k: sum(1 for r in recs if r["attend"] == k) for k in ATTEND}
    att_n = sum(att.values())
    attend_rate = round(100 * (att["출"] + att["지"]) / att_n) if att_n else None
    hws = [r for r in recs if r["hw"]]
    hw_rate = round(100 * sum(1 if r["hw"] == "O" else 0.5 if r["hw"] == "△" else 0 for r in hws) / len(hws)) if hws else None

    tests = [r for r in recs if r["score"] is not None]
    # 같은 날 같은 반 평균 (100점 환산)
    keys = {(r["class_id"], r["day"]) for r in tests if r["class_id"]}
    class_avg: dict = {}
    if keys:
        rows = db.execute(select(CareRecord.class_id, CareRecord.day, CareRecord.score)
                          .where(CareRecord.class_id.in_({k[0] for k in keys}), CareRecord.day.in_({k[1] for k in keys}),
                                 CareRecord.score.is_not(None))).all()
        totals = {(cd.class_id, cd.day): (cd.test_total or 100) for cd in db.execute(
            select(CareClassDay).where(CareClassDay.class_id.in_({k[0] for k in keys}), CareClassDay.day.in_({k[1] for k in keys}))).scalars()}
        acc: dict = {}
        for cid, d, sc in rows:
            acc.setdefault((cid, d), []).append(100 * sc / (totals.get((cid, d)) or 100))
        class_avg = {k: round(sum(v) / len(v)) for k, v in acc.items() if len(v) >= 2}
    for t in tests:
        t["class_avg"] = class_avg.get((t["class_id"], t["day"]))
    avg = round(sum(t["pct"] for t in tests) / len(tests)) if tests else None

    # 진도: 교재별로 모으기
    by_book: dict[int, dict] = {}
    free: list[dict] = []
    for r in recs:
        if r["items"]:
            for it in r["items"]:
                g = by_book.setdefault(it["b"], {"u": set(), "p": None, "days": set()})
                g["u"].update(it.get("u") or [])
                g["days"].add(r["day"])
                if it.get("p"):
                    a, z = it["p"]
                    g["p"] = [min(a, g["p"][0]), max(z, g["p"][1])] if g["p"] else [a, z]
        elif r["progress"]:
            free.append({"label": r["label"], "text": r["progress"]})
    books = {b.id: b for b in db.execute(select(CareBook).where(CareBook.id.in_(set(by_book) or {0}))).scalars()}
    progress = []
    for bid, g in by_book.items():
        b = books.get(bid)
        if b is None or not b.show:
            continue
        units = [b.units[i] for i in sorted(g["u"]) if i < len(b.units or [])]
        progress.append({"book": b, "units": units, "pages": g["p"], "n_units": len(b.units or []), "done_upto": max(g["u"]) + 1 if g["u"] else 0})
    progress.sort(key=lambda x: x["book"].title)

    photos = photos_for(db, s.id, start, end, limit=24)
    return {"recs": recs, "att": att, "att_n": att_n, "attend_rate": attend_rate, "hws": hws, "hw_rate": hw_rate,
            "tests": tests, "avg": avg, "progress": progress, "free": free, "photos": photos,
            "lessons": len(recs), "next_hw": next((r["next_hw"] for r in reversed(recs) if r["next_hw"]), "")}


def month_range(ym: str | None = None) -> tuple[date, date]:
    from calendar import monthrange
    t = today()
    try:
        y, m = (int(x) for x in (ym or "").split("-"))
        date(y, m, 1)
    except ValueError:
        y, m = t.year, t.month
    return date(y, m, 1), date(y, m, monthrange(y, m)[1])


# ── 학부모 알림: 매일 / 주 1회 모아서 ─────────────────────────────────────────


def send_opts(cls) -> dict:
    o = dict(cls.care_opts or {})
    o["mode"] = "weekly" if o.get("mode") == "weekly" else "daily"
    o["dow"] = int(o.get("dow", 4)) % 7  # 0=월 … 4=금
    o["hour"] = max(0, min(23, int(o.get("hour", 18))))
    return o


def weekly_due(o: dict, now_: datetime | None = None) -> datetime:
    """가장 최근의 '보내는 요일·시각' (지금보다 앞)."""
    t = now_ or datetime.now(KST)
    d = t.date() - timedelta(days=(t.weekday() - o["dow"]) % 7)
    due = datetime.combine(d, datetime.min.time(), KST).replace(hour=o["hour"])
    return due if due <= t else due - timedelta(days=7)


def week_text(name: str, ms: list[dict], start: date, end: date) -> tuple[str, str]:
    """일주일치 기록 → 알림 제목·본문."""
    ms = sorted(ms, key=lambda m: m["day"])
    parts = []
    att = [m for m in ms if m["attend"]]
    if att:
        parts.append(f"출석 {sum(1 for m in att if m['attend'] != '결')}/{len(att)}")
    hw = [m for m in ms if m["hw"]]
    if hw:
        parts.append(f"숙제 완료 {sum(1 for m in hw if m['hw'] == 'O')}/{len(hw)}")
    sc = [m["pct"] for m in ms if m["pct"] is not None]
    if sc:
        parts.append(f"시험 평균 {round(sum(sc) / len(sc))}점")
    body = " · ".join(parts)
    prog = next((m["progress"] for m in reversed(ms) if m["progress"]), "")
    if prog:
        body += ("\n" if body else "") + f"진도: {prog}"
    com = [f"{m['label']} {m['comment']}" for m in ms if m["comment"]]
    if com:
        body += ("\n" if body else "") + " / ".join(com)
    rng = f"{start.month}/{start.day}~{end.month}/{end.day}"
    return f"{name} · 이번 주 수업 기록 ({rng})", (body or f"이번 주 수업 기록 {len(ms)}일치가 올라왔어요.")[:240]


def weekly_catch_up() -> int:
    """'주 1회 모아서' 반: 보내는 시각이 지났는데 아직 안 보냈으면 그 주 기록을 학생마다 한 번에."""
    from . import push
    from .db import session_scope
    from .models import ClassGroup
    sent = 0
    with session_scope() as db:
        for cls in db.execute(select(ClassGroup).where(ClassGroup.active.is_(True))).scalars():
            o = send_opts(cls)
            if o["mode"] != "weekly":
                continue
            due = weekly_due(o)
            last = o.get("last")
            if last and datetime.fromisoformat(last) >= due:
                continue
            o["last"] = due.isoformat()
            cls.care_opts = o
            end = due.date() if o["hour"] >= 12 else due.date() - timedelta(days=1)
            start = end - timedelta(days=6)
            studs = list(db.execute(select(Student).where(Student.class_id == cls.id, Student.active.is_(True))).scalars())
            msgs = []
            for s in studs:
                ms = [m for m in records_for(db, s.id, since=start, until=end, limit=14)]
                if not ms:
                    continue
                title, body = week_text(s.name, ms, start, end)
                msgs.append({"student_id": s.id, "title": title, "body": body, "url": f"/p/{ensure_token(db, s)}"})
            db.commit()
            if msgs:
                push.deliver_later(cls.academy_id, msgs, "record")
                sent += len(msgs)
    return sent
