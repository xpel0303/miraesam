"""사이트에 들어 있는 기본 단어장 (학원마다 서버 시작 때 넣음, 레벨테스트 기본 시험지처럼).

- suneung1200.json: 수능 영어 어휘 1200 (고등 · 30일, 하루 40단어, Day = src) — 원장님 소책자(12/14), 교육부 기본 어휘 목록 기준.
- 표시: WordList.source_kind = version (예 'builtin1'). 버전을 올리면 단어를 새것으로 바꿈.
  선생님이 같은 이름으로 직접 올린 단어장(source_kind 가 builtin 아님)은 건드리지 않음.
"""
import json
import logging
import threading
from pathlib import Path

from sqlalchemy import select

log = logging.getLogger(__name__)
DIR = Path(__file__).parent


def _packs() -> list[dict]:
    return [json.loads(p.read_text("utf-8")) for p in sorted(DIR.glob("*.json"))]


def seed(db) -> int:
    from ...models import Academy, WordList
    n = 0
    packs = _packs()
    for academy_id in db.execute(select(Academy.id)).scalars():
        for pk in packs:
            wl = db.execute(select(WordList).where(WordList.academy_id == academy_id, WordList.is_base.is_(True),
                                                   WordList.title == pk["title"])).scalars().first()
            if wl is not None and (wl.source_kind == pk["version"] or not str(wl.source_kind).startswith("builtin")):
                continue
            if wl is None:
                wl = WordList(academy_id=academy_id, title=pk["title"], is_base=True)
                db.add(wl)
            wl.words, wl.level, wl.status, wl.error, wl.source_kind = pk["words"], pk.get("level", ""), "done", None, pk["version"]
            wl.source_text = "\n".join(w["word"] for w in pk["words"])
            n += 1
        db.commit()
    return n


def seed_background():
    from ...db import SessionLocal

    def run():
        try:
            with SessionLocal() as db:
                if (k := seed(db)):
                    log.info("기본 단어장 %d개를 넣었어요.", k)
        except Exception:  # noqa: BLE001
            log.exception("기본 단어장 넣기 실패")

    threading.Thread(target=run, daemon=True, name="vocab-seed").start()
