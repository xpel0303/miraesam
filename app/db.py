from contextlib import contextmanager

from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from .config import DATABASE_URL

_is_sqlite = DATABASE_URL.startswith("sqlite")

engine = create_engine(
    DATABASE_URL,
    connect_args={"check_same_thread": False} if _is_sqlite else {},
    pool_pre_ping=True,
)
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


class Base(DeclarativeBase):
    pass


def get_db():
    """FastAPI 의존성: 요청마다 세션 하나."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


@contextmanager
def session_scope():
    """백그라운드 작업용 세션."""
    db = SessionLocal()
    try:
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


# 이미 만들어진 표에 나중에 더한 칸 (create_all 은 새 표만 만들고, 있는 표에 칸을 더하지 않음)
#   (표, 칸, SQL 자료형, 기본값)
ADDED_COLUMNS = [
    ("essays", "student_id", "INTEGER", "NULL"),  # 숙제로 낸 라이팅 첨삭
    ("essays", "homework_id", "INTEGER", "NULL"),
    ("teachers", "perms", "JSON", "NULL"),  # 선생님 권한(기능 목록)
    ("academies", "app_icon", "TEXT", "NULL"),  # 홈 화면 앱 아이콘
    ("class_groups", "care_opts", "JSON", "NULL"),  # 학부모 알림 매일/주 1회 모아서
    ("care_books", "category", "VARCHAR(10)", "''"),  # 교재 구분 phonics/reading/grammar/writing
    ("word_lists", "is_base", "BOOLEAN", "false"),  # 기본 단어장
    ("exam_responses", "meta", "JSON", "'{}'"),  # 온라인 시험: 시작·제출 시각
    ("academies", "lt_token", "VARCHAR(16)", "NULL"),  # 레벨테스트 공용 링크
    ("jobs", "started_at", "TIMESTAMP WITH TIME ZONE", "NULL"),  # 예상 소요시간 계산용
    ("jobs", "start_progress", "INTEGER", "0"),
    ("bank_questions", "review", "VARCHAR(6)", "''"),  # 문법뱅크 검수 상태
    ("jobs", "finished_at", "TIMESTAMP WITH TIME ZONE", "NULL"),
    ("bank_questions", "tier", "VARCHAR(4)", "''"),  # 문법뱅크 학년 단계 g1~g7
    ("bank_questions", "sub_id", "VARCHAR(12)", "''"),  # 문법뱅크 소분류 번호
    ("bank_questions", "old_cat", "VARCHAR(60)", "''"),  # 재배치 전 원래 대분류·세부 (규칙 다시 돌릴 때 기준)
    ("bank_questions", "old_sub", "VARCHAR(400)", "''"),
    ("homework_results", "stages", "JSON", "'{}'"),  # 단어 숙제 단계별 진행 (암기·리콜·스펠·게임)
    ("students", "parent_token", "VARCHAR(16)", "NULL"),  # 학습관리: 학부모 화면 링크
    ("students", "parent_seen_at", "TIMESTAMP WITH TIME ZONE", "NULL"),
    ("students", "family", "VARCHAR(16)", "NULL"),  # 학습관리: 형제 묶기
    ("care_class_days", "prog_items", "JSON", "'[]'"),  # 학습관리: 교재 목차로 고른 진도
    ("care_records", "prog_items", "JSON", "'[]'"),
]


def migrate():
    from sqlalchemy import inspect, text

    insp = inspect(engine)
    tables = set(insp.get_table_names())
    with engine.begin() as conn:
        for table, col, typ, default in ADDED_COLUMNS:
            if table in tables and col not in {c["name"] for c in insp.get_columns(table)}:
                conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {col} {typ} DEFAULT {default}"))


def init_db():
    from . import models  # noqa: F401  (모델 등록)
    Base.metadata.create_all(engine)
    migrate()
