"""DB 모델.

0단계(기반)에서 만드는 테이블:
  academies  학원 (이름·로고·대표색·선생님 초대 코드)
  teachers   선생님 계정 (아이디+PIN, 개인 Gemini 키)
  schools    학교
  class_groups 반
  students   학생 (학생 접속 코드 포함)
  jobs       작업 대기열 (서버가 재시작돼도 이어서 실행)
  stored_files 만든 PDF 등 결과 파일 (무료 서버 디스크가 지워지므로 DB에 보관)

1단계 이후(기출 분석 등)의 테이블은 이 위에 추가합니다.
"""
from datetime import date, datetime, timezone

from sqlalchemy import (
    Boolean,
    JSON,
    Boolean,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    LargeBinary,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .db import Base


def now():
    return datetime.now(timezone.utc)


class Academy(Base):
    __tablename__ = "academies"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100))
    logo: Mapped[str | None] = mapped_column(Text, nullable=True)  # data URL
    app_icon: Mapped[str | None] = mapped_column(Text, nullable=True)  # 홈 화면 앱 아이콘 (data URL, 없으면 logo)
    brand_color: Mapped[str] = mapped_column(String(9), default="#1B2A5C")
    invite_code: Mapped[str] = mapped_column(String(12), unique=True, index=True)
    lt_token: Mapped[str | None] = mapped_column(String(16), nullable=True, index=True)  # 레벨테스트 공용 링크 /lt/{lt_token}
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)

    teachers: Mapped[list["Teacher"]] = relationship(back_populates="academy")


class Teacher(Base):
    __tablename__ = "teachers"

    id: Mapped[int] = mapped_column(primary_key=True)
    academy_id: Mapped[int] = mapped_column(ForeignKey("academies.id"), index=True)
    login_id: Mapped[str] = mapped_column(String(40), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(40))
    pin_hash: Mapped[str] = mapped_column(String(200))
    role: Mapped[str] = mapped_column(String(10), default="teacher")  # owner | teacher
    gemini_key_enc: Mapped[str | None] = mapped_column(Text, nullable=True)
    gemini_model: Mapped[str | None] = mapped_column(String(60), nullable=True)
    perms: Mapped[list | None] = mapped_column(JSON, nullable=True)  # 들어갈 수 있는 기능 key 목록 (None = 전부, 원장은 늘 전부)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)

    academy: Mapped[Academy] = relationship(back_populates="teachers")

    def can(self, key: str | None) -> bool:
        return key is None or self.role == "owner" or self.perms is None or key in self.perms


class School(Base):
    __tablename__ = "schools"
    __table_args__ = (UniqueConstraint("academy_id", "name"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    academy_id: Mapped[int] = mapped_column(ForeignKey("academies.id"), index=True)
    name: Mapped[str] = mapped_column(String(60))
    level: Mapped[str] = mapped_column(String(4), default="고")  # 초 | 중 | 고
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class ClassGroup(Base):
    __tablename__ = "class_groups"

    id: Mapped[int] = mapped_column(primary_key=True)
    academy_id: Mapped[int] = mapped_column(ForeignKey("academies.id"), index=True)
    name: Mapped[str] = mapped_column(String(60))
    teacher_id: Mapped[int | None] = mapped_column(ForeignKey("teachers.id"), nullable=True)
    schedule: Mapped[str | None] = mapped_column(String(100), nullable=True)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    care_opts: Mapped[dict | None] = mapped_column(JSON, nullable=True)  # 학부모 알림: {"mode": "daily"|"weekly", "dow": 0~6, "hour": 0~23, "last": iso}
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)

    teacher: Mapped[Teacher | None] = relationship()


class Student(Base):
    __tablename__ = "students"

    id: Mapped[int] = mapped_column(primary_key=True)
    academy_id: Mapped[int] = mapped_column(ForeignKey("academies.id"), index=True)
    name: Mapped[str] = mapped_column(String(40))
    school_id: Mapped[int | None] = mapped_column(ForeignKey("schools.id"), nullable=True)
    grade: Mapped[str | None] = mapped_column(String(6), nullable=True)  # 중1~고3
    class_id: Mapped[int | None] = mapped_column(ForeignKey("class_groups.id"), nullable=True)
    parent_phone: Mapped[str | None] = mapped_column(String(20), nullable=True)
    access_code: Mapped[str] = mapped_column(String(8), unique=True, index=True)
    memo: Mapped[str | None] = mapped_column(Text, nullable=True)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    parent_token: Mapped[str | None] = mapped_column(String(16), nullable=True, index=True)  # 학부모 화면 /p/{parent_token}
    parent_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)  # 학부모가 마지막으로 본 때 ('새 기록' 표시용)
    family: Mapped[str | None] = mapped_column(String(16), nullable=True, index=True)  # 형제 묶기: 같은 값이면 학부모 앱 하나로 같이 봄

    school: Mapped[School | None] = relationship()
    class_group: Mapped[ClassGroup | None] = relationship()


class StoredFile(Base):
    __tablename__ = "stored_files"

    id: Mapped[int] = mapped_column(primary_key=True)
    academy_id: Mapped[int] = mapped_column(ForeignKey("academies.id"), index=True)
    filename: Mapped[str] = mapped_column(String(200))
    mime: Mapped[str] = mapped_column(String(80))
    data: Mapped[bytes] = mapped_column(LargeBinary)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class Workbook(Base):
    """내용이해 워크북 한 권 (지문 최대 6개).

    passages: [{title, target_grammar, passage, passage_ko, ox_ko_short[...], ..., vocab[...],
                status: waiting|making|done|failed, error, warnings[]}]
    options:  {start_number, show_grammar, show_translation, split: [6, 4]}
    """

    __tablename__ = "workbooks"

    id: Mapped[int] = mapped_column(primary_key=True)
    academy_id: Mapped[int] = mapped_column(ForeignKey("academies.id"), index=True)
    teacher_id: Mapped[int | None] = mapped_column(ForeignKey("teachers.id"), nullable=True)
    title: Mapped[str] = mapped_column(String(120))
    options: Mapped[dict] = mapped_column(JSON, default=dict)
    passages: Mapped[list] = mapped_column(JSON, default=list)
    problem_file_id: Mapped[int | None] = mapped_column(ForeignKey("stored_files.id"), nullable=True)
    answer_file_id: Mapped[int | None] = mapped_column(ForeignKey("stored_files.id"), nullable=True)
    last_job_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, onupdate=now)

    teacher: Mapped["Teacher | None"] = relationship()


class AnalysisSet(Base):
    """지문 분석본 한 묶음 (지문 최대 6개 → PDF 한 파일).

    passages: [{title, passage, level, sentences_src[...], status, error, warnings[],
                title_en, title_ko, sentences[...], summary{...}, vocab[...]}]
    options:  {layout: "split" | "single", show_background, show_vocab, show_visual(정리 그림)}
    """

    __tablename__ = "analysis_sets"

    id: Mapped[int] = mapped_column(primary_key=True)
    academy_id: Mapped[int] = mapped_column(ForeignKey("academies.id"), index=True)
    teacher_id: Mapped[int | None] = mapped_column(ForeignKey("teachers.id"), nullable=True)
    title: Mapped[str] = mapped_column(String(120))
    options: Mapped[dict] = mapped_column(JSON, default=dict)
    passages: Mapped[list] = mapped_column(JSON, default=list)
    file_id: Mapped[int | None] = mapped_column(ForeignKey("stored_files.id"), nullable=True)
    last_job_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, onupdate=now)

    teacher: Mapped["Teacher | None"] = relationship()


class WordList(Base):
    """단어장. words: [{word, pos, meaning, syn, ant, example, example_ko}]"""

    __tablename__ = "word_lists"

    id: Mapped[int] = mapped_column(primary_key=True)
    academy_id: Mapped[int] = mapped_column(ForeignKey("academies.id"), index=True)
    teacher_id: Mapped[int | None] = mapped_column(ForeignKey("teachers.id"), nullable=True)
    title: Mapped[str] = mapped_column(String(120))
    source_kind: Mapped[str] = mapped_column(String(10), default="passage")  # passage | list
    source_text: Mapped[str] = mapped_column(Text, default="")
    level: Mapped[str] = mapped_column(String(20), default="")
    words: Mapped[list] = mapped_column(JSON, default=list)
    is_base: Mapped[bool] = mapped_column(Boolean, default=False)  # 기본 단어장 (엑셀로 올린 학원 공용 교재 단어장, Day = src)
    status: Mapped[str] = mapped_column(String(10), default="waiting")  # waiting|making|done|failed
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    last_job_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, onupdate=now)

    teacher: Mapped["Teacher | None"] = relationship()
    classes: Mapped[list["ClassGroup"]] = relationship(secondary="word_list_classes")


class WordListClass(Base):
    """단어장을 어느 반에 내줬는지."""

    __tablename__ = "word_list_classes"

    list_id: Mapped[int] = mapped_column(ForeignKey("word_lists.id", ondelete="CASCADE"), primary_key=True)
    class_id: Mapped[int] = mapped_column(ForeignKey("class_groups.id", ondelete="CASCADE"), primary_key=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class QuizResult(Base):
    """학생이 푼 단어 퀴즈 한 번. wrong: [{word, answer, given}]"""

    __tablename__ = "quiz_results"

    id: Mapped[int] = mapped_column(primary_key=True)
    academy_id: Mapped[int] = mapped_column(ForeignKey("academies.id"), index=True)
    student_id: Mapped[int] = mapped_column(ForeignKey("students.id", ondelete="CASCADE"), index=True)
    list_id: Mapped[int] = mapped_column(ForeignKey("word_lists.id", ondelete="CASCADE"), index=True)
    mode: Mapped[str] = mapped_column(String(12))  # mc_en (영→한 객관식) | mc_ko | write_ko | write_en
    total: Mapped[int] = mapped_column(Integer)
    correct: Mapped[int] = mapped_column(Integer)
    wrong: Mapped[list] = mapped_column(JSON, default=list)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)

    student: Mapped["Student"] = relationship()


class GrammarSet(Base):
    """어법 문제 한 세트.

    options:   {counts: {paren: 6, ...}, under5: bool, count: bool, level, show_grammar}
    passages:  [지문 텍스트, ...] (지문형 문제용, 최대 3개)
    questions: [{type, ...문항 필드, explain}]  — 순서대로 번호가 매겨짐
    """

    __tablename__ = "grammar_sets"

    id: Mapped[int] = mapped_column(primary_key=True)
    academy_id: Mapped[int] = mapped_column(ForeignKey("academies.id"), index=True)
    teacher_id: Mapped[int | None] = mapped_column(ForeignKey("teachers.id"), nullable=True)
    title: Mapped[str] = mapped_column(String(120))
    target: Mapped[str] = mapped_column(String(120), default="")
    options: Mapped[dict] = mapped_column(JSON, default=dict)
    passages: Mapped[list] = mapped_column(JSON, default=list)
    questions: Mapped[list] = mapped_column(JSON, default=list)
    status: Mapped[str] = mapped_column(String(10), default="waiting")
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    warnings: Mapped[list] = mapped_column(JSON, default=list)
    file_id: Mapped[int | None] = mapped_column(ForeignKey("stored_files.id"), nullable=True)
    last_job_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, onupdate=now)

    teacher: Mapped["Teacher | None"] = relationship()


class VariantSet(Base):
    """변형문제 한 세트. passages: [{title, text}], options: {types: [...], level}, questions: [{type, p(지문 번호), ...}]"""

    __tablename__ = "variant_sets"

    id: Mapped[int] = mapped_column(primary_key=True)
    academy_id: Mapped[int] = mapped_column(ForeignKey("academies.id"), index=True)
    teacher_id: Mapped[int | None] = mapped_column(ForeignKey("teachers.id"), nullable=True)
    title: Mapped[str] = mapped_column(String(120))
    options: Mapped[dict] = mapped_column(JSON, default=dict)
    passages: Mapped[list] = mapped_column(JSON, default=list)
    questions: Mapped[list] = mapped_column(JSON, default=list)
    status: Mapped[str] = mapped_column(String(10), default="waiting")
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    warnings: Mapped[list] = mapped_column(JSON, default=list)
    file_id: Mapped[int | None] = mapped_column(ForeignKey("stored_files.id"), nullable=True)
    last_job_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, onupdate=now)

    teacher: Mapped["Teacher | None"] = relationship()


class SentenceSet(Base):
    """문장 시험지. passages: [{title, text, sentences[], rows[{n, en, ko, keys}], status, error, warnings}]
    options: {types, shuffle, hint: none|count|first, level, seed}"""

    __tablename__ = "sentence_sets"

    id: Mapped[int] = mapped_column(primary_key=True)
    academy_id: Mapped[int] = mapped_column(ForeignKey("academies.id"), index=True)
    teacher_id: Mapped[int | None] = mapped_column(ForeignKey("teachers.id"), nullable=True)
    title: Mapped[str] = mapped_column(String(120))
    options: Mapped[dict] = mapped_column(JSON, default=dict)
    passages: Mapped[list] = mapped_column(JSON, default=list)
    file_id: Mapped[int | None] = mapped_column(ForeignKey("stored_files.id"), nullable=True)
    last_job_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, onupdate=now)

    teacher: Mapped["Teacher | None"] = relationship()


class TextbookSet(Base):
    """본문 워크북 (10단계). passages: [{title, text, rows[{n, en, ko, en_blanks, ko_blanks, verbs, grammar, chunks, shuffled, keywords}],
    odd[{n, text, wrong}], status, error, warnings}]   options: {lesson, book, level, sections[]}"""

    __tablename__ = "textbook_sets"

    id: Mapped[int] = mapped_column(primary_key=True)
    academy_id: Mapped[int] = mapped_column(ForeignKey("academies.id"), index=True)
    teacher_id: Mapped[int | None] = mapped_column(ForeignKey("teachers.id"), nullable=True)
    title: Mapped[str] = mapped_column(String(120))
    options: Mapped[dict] = mapped_column(JSON, default=dict)
    passages: Mapped[list] = mapped_column(JSON, default=list)
    file_id: Mapped[int | None] = mapped_column(ForeignKey("stored_files.id"), nullable=True)
    last_job_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, onupdate=now)

    teacher: Mapped["Teacher | None"] = relationship()


class SummarySet(Base):
    """지문 정리 (지문 한쪽 정리). passages: [{title, text, out{title, topic, purpose, summary[3], translation, vocab[], sentences[{en[], ko[]}]},
    status, error, warnings}]   options: {level, show_lines}"""

    __tablename__ = "summary_sets"

    id: Mapped[int] = mapped_column(primary_key=True)
    academy_id: Mapped[int] = mapped_column(ForeignKey("academies.id"), index=True)
    teacher_id: Mapped[int | None] = mapped_column(ForeignKey("teachers.id"), nullable=True)
    title: Mapped[str] = mapped_column(String(120))
    options: Mapped[dict] = mapped_column(JSON, default=dict)
    passages: Mapped[list] = mapped_column(JSON, default=list)
    file_id: Mapped[int | None] = mapped_column(ForeignKey("stored_files.id"), nullable=True)
    last_job_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, onupdate=now)

    teacher: Mapped["Teacher | None"] = relationship()


class FlowSet(Base):
    """흐름분석. passages: [{title, text, out{title, gist, top, branches[{head, body}], result{head, items[]}, comic[{words[], ko, scene}]},
    img (StoredFile id), img_error, status, error, warnings}]   options: {level, dirty}"""

    __tablename__ = "flow_sets"

    id: Mapped[int] = mapped_column(primary_key=True)
    academy_id: Mapped[int] = mapped_column(ForeignKey("academies.id"), index=True)
    teacher_id: Mapped[int | None] = mapped_column(ForeignKey("teachers.id"), nullable=True)
    title: Mapped[str] = mapped_column(String(120))
    options: Mapped[dict] = mapped_column(JSON, default=dict)
    passages: Mapped[list] = mapped_column(JSON, default=list)
    file_id: Mapped[int | None] = mapped_column(ForeignKey("stored_files.id"), nullable=True)
    last_job_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, onupdate=now)

    teacher: Mapped["Teacher | None"] = relationship()


class ParaphraseSet(Base):
    """지문 변형. passages: [{title, text, strength, out, notes[], ratio, status, error, warnings}]
    options: {level, focus, show_compare}"""

    __tablename__ = "paraphrase_sets"

    id: Mapped[int] = mapped_column(primary_key=True)
    academy_id: Mapped[int] = mapped_column(ForeignKey("academies.id"), index=True)
    teacher_id: Mapped[int | None] = mapped_column(ForeignKey("teachers.id"), nullable=True)
    title: Mapped[str] = mapped_column(String(120))
    options: Mapped[dict] = mapped_column(JSON, default=dict)
    passages: Mapped[list] = mapped_column(JSON, default=list)
    file_id: Mapped[int | None] = mapped_column(ForeignKey("stored_files.id"), nullable=True)
    last_job_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, onupdate=now)

    teacher: Mapped["Teacher | None"] = relationship()


class Exam(Base):
    """채점·리포트용 시험 한 회 (학교 내신, 학원 모의고사 등).

    items:   [{n, kind: mc|sa, answer, points, type, source}]  — reports/spec.py 참고
    options: {open: 학생 답 제출 받기, reveal: 제출 후 학생에게 점수 보여주기}
    """

    __tablename__ = "exams"

    id: Mapped[int] = mapped_column(primary_key=True)
    academy_id: Mapped[int] = mapped_column(ForeignKey("academies.id"), index=True)
    teacher_id: Mapped[int | None] = mapped_column(ForeignKey("teachers.id"), nullable=True)
    title: Mapped[str] = mapped_column(String(120))
    school_id: Mapped[int | None] = mapped_column(ForeignKey("schools.id"), nullable=True)
    exam_date: Mapped[str] = mapped_column(String(10), default="")  # YYYY-MM-DD
    items: Mapped[list] = mapped_column(JSON, default=list)
    options: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, onupdate=now)

    teacher: Mapped["Teacher | None"] = relationship()
    school: Mapped["School | None"] = relationship()
    classes: Mapped[list["ClassGroup"]] = relationship(secondary="exam_classes")


class ExamClass(Base):
    __tablename__ = "exam_classes"

    exam_id: Mapped[int] = mapped_column(ForeignKey("exams.id", ondelete="CASCADE"), primary_key=True)
    class_id: Mapped[int] = mapped_column(ForeignKey("class_groups.id", ondelete="CASCADE"), primary_key=True)


class ExamResponse(Base):
    """학생 한 명의 답안. answers {"1": "3"}, sa_scores {"21": 4.5}, sa_text {"21": "..."}"""

    __tablename__ = "exam_responses"
    __table_args__ = (UniqueConstraint("exam_id", "student_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    academy_id: Mapped[int] = mapped_column(ForeignKey("academies.id"), index=True)
    exam_id: Mapped[int] = mapped_column(ForeignKey("exams.id", ondelete="CASCADE"), index=True)
    student_id: Mapped[int] = mapped_column(ForeignKey("students.id", ondelete="CASCADE"), index=True)
    answers: Mapped[dict] = mapped_column(JSON, default=dict)
    sa_scores: Mapped[dict] = mapped_column(JSON, default=dict)
    sa_text: Mapped[dict] = mapped_column(JSON, default=dict)
    comment: Mapped[str] = mapped_column(Text, default="")
    by: Mapped[str] = mapped_column(String(10), default="teacher")  # teacher | student
    meta: Mapped[dict] = mapped_column(JSON, default=dict)  # 온라인 시험: {started_at, submitted_at, late}
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, onupdate=now)

    student: Mapped["Student"] = relationship()


class Homework(Base):
    """숙제 한 건 (할 일 여러 개).

    tasks: [{kind: vocab|ox|omr|check, title, ...}]  — homework/spec.py 참고.
           채점에 필요한 정답(OX 문항, 답 입력 정답)은 만들 때 복사해 두므로 원본 자료를 고쳐도 숙제 채점은 그대로입니다.
    options: {reveal: 제출 후 정답·해설 보여주기}
    """

    __tablename__ = "homeworks"

    id: Mapped[int] = mapped_column(primary_key=True)
    academy_id: Mapped[int] = mapped_column(ForeignKey("academies.id"), index=True)
    teacher_id: Mapped[int | None] = mapped_column(ForeignKey("teachers.id"), nullable=True)
    title: Mapped[str] = mapped_column(String(120))
    due: Mapped[str] = mapped_column(String(10), default="")  # YYYY-MM-DD
    memo: Mapped[str] = mapped_column(Text, default="")
    tasks: Mapped[list] = mapped_column(JSON, default=list)
    options: Mapped[dict] = mapped_column(JSON, default=dict)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, onupdate=now)

    teacher: Mapped["Teacher | None"] = relationship()
    classes: Mapped[list["ClassGroup"]] = relationship(secondary="homework_classes")


class HomeworkClass(Base):
    __tablename__ = "homework_classes"

    homework_id: Mapped[int] = mapped_column(ForeignKey("homeworks.id", ondelete="CASCADE"), primary_key=True)
    class_id: Mapped[int] = mapped_column(ForeignKey("class_groups.id", ondelete="CASCADE"), primary_key=True)


class HomeworkResult(Base):
    """학생 한 명 × 할 일 하나의 결과. 다시 풀면 attempts 가 늘고 best 는 최고 점수(%)."""

    __tablename__ = "homework_results"
    __table_args__ = (UniqueConstraint("homework_id", "student_id", "task"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    academy_id: Mapped[int] = mapped_column(ForeignKey("academies.id"), index=True)
    homework_id: Mapped[int] = mapped_column(ForeignKey("homeworks.id", ondelete="CASCADE"), index=True)
    student_id: Mapped[int] = mapped_column(ForeignKey("students.id", ondelete="CASCADE"), index=True)
    task: Mapped[int] = mapped_column(Integer)
    correct: Mapped[int] = mapped_column(Integer, default=0)
    total: Mapped[int] = mapped_column(Integer, default=0)
    best: Mapped[int] = mapped_column(Integer, default=0)  # 최고 점수 %
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    done: Mapped[bool] = mapped_column(Boolean, default=False)  # 통과(또는 체크) 여부
    late: Mapped[bool] = mapped_column(Boolean, default=False)
    detail: Mapped[list] = mapped_column(JSON, default=list)  # 마지막 시도의 틀린 문항
    stages: Mapped[dict] = mapped_column(JSON, default=dict)  # 단어 숙제: {learn: true, recall: true, spell: true, game: 최고 기록(초)}
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, onupdate=now)


class ExamPaper(Base):
    """기출 분석: 학교 시험지 한 회.

    pages:     [{file_id, rot, w, h}]  쪽 이미지 (방향 보정된 JPEG)
    chunks:    {"0": {...Gemini 답}, "2": {...}}  2쪽씩 뽑은 원본 (재시작하면 이어서)
    questions: [{label, n, kind, points, stem, group, passage, box, choices[], conditions, type, point, pages[]}]
    meta:      {grade, year, semester, term, subject, date, ...} 시험지 머리말에서 읽은 것
    """

    __tablename__ = "exam_papers"

    id: Mapped[int] = mapped_column(primary_key=True)
    academy_id: Mapped[int] = mapped_column(ForeignKey("academies.id"), index=True)
    teacher_id: Mapped[int | None] = mapped_column(ForeignKey("teachers.id"), nullable=True)
    title: Mapped[str] = mapped_column(String(120))
    school_id: Mapped[int | None] = mapped_column(ForeignKey("schools.id"), nullable=True)
    grade: Mapped[str] = mapped_column(String(6), default="")  # 고1
    year: Mapped[int | None] = mapped_column(Integer, nullable=True)
    semester: Mapped[int | None] = mapped_column(Integer, nullable=True)  # 1 | 2
    term: Mapped[int | None] = mapped_column(Integer, nullable=True)  # 1차 | 2차
    meta: Mapped[dict] = mapped_column(JSON, default=dict)
    pages: Mapped[list] = mapped_column(JSON, default=list)
    chunks: Mapped[dict] = mapped_column(JSON, default=dict)
    questions: Mapped[list] = mapped_column(JSON, default=list)
    status: Mapped[str] = mapped_column(String(10), default="waiting")  # waiting|making|done|failed
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    warnings: Mapped[list] = mapped_column(JSON, default=list)
    file_id: Mapped[int | None] = mapped_column(ForeignKey("stored_files.id"), nullable=True)
    report_exam_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    last_job_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, onupdate=now)

    teacher: Mapped["Teacher | None"] = relationship()
    school: Mapped["School | None"] = relationship()


class Job(Base):
    """오래 걸리는 작업(Gemini 호출, PDF 생성)을 맡기는 대기열.

    status: queued → running → done | failed
    step:   화면에 보여줄 현재 단계 이름 (예: "2/6쪽 읽는 중")
    """

    __tablename__ = "jobs"

    id: Mapped[int] = mapped_column(primary_key=True)
    academy_id: Mapped[int] = mapped_column(ForeignKey("academies.id"), index=True)
    teacher_id: Mapped[int | None] = mapped_column(ForeignKey("teachers.id"), nullable=True)
    kind: Mapped[str] = mapped_column(String(40), index=True)
    title: Mapped[str] = mapped_column(String(200), default="")
    status: Mapped[str] = mapped_column(String(10), default="queued", index=True)
    step: Mapped[str] = mapped_column(String(200), default="대기 중")
    progress: Mapped[int] = mapped_column(Integer, default=0)  # 0~100
    payload: Mapped[dict] = mapped_column(JSON, default=dict)
    result: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)  # 이번에 돌기 시작한 때
    start_progress: Mapped[int | None] = mapped_column(Integer, nullable=True, default=0)  # 그때 진행률 (이어서 할 때)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, onupdate=now)


class LevelTest(Base):
    """레벨테스트 시험지 한 개 (예: 초등 저학년, 중고등 Type A).

    spec:   {sections: [{id, title, instruction, groups: [{part, note, passage, wordbank[], image,
             questions: [{n, type: mc|mc_multi|fill|order|short, q, choices{A..E}, answer, skill, image, chunks[], joinChar, prompt}]}]}]}
    images: {"이름": stored_file_id}  — 문항의 image 값이 이 이름을 가리킴
    """

    __tablename__ = "level_tests"

    id: Mapped[int] = mapped_column(primary_key=True)
    academy_id: Mapped[int] = mapped_column(ForeignKey("academies.id"), index=True)
    title: Mapped[str] = mapped_column(String(80))
    sub: Mapped[str] = mapped_column(String(120), default="")
    sort: Mapped[int] = mapped_column(Integer, default=0)
    active: Mapped[bool] = mapped_column(Boolean, default=False)
    show_result: Mapped[bool] = mapped_column(Boolean, default=True)
    minutes: Mapped[int] = mapped_column(Integer, default=0)
    spec: Mapped[dict] = mapped_column(JSON, default=dict)
    audio_file_id: Mapped[int | None] = mapped_column(ForeignKey("stored_files.id"), nullable=True)
    images: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, onupdate=now)


class LevelResult(Base):
    """레벨테스트 응시 한 번. key: 응시 화면 주소(/lt/r/{key})용 추측 불가 문자열.

    student_id 가 있으면 재원생(접속 코드로 응시), 없으면 공용 링크로 들어온 신규 학생.
    report: 제출할 때 계산해 둔 리포트 (나중에 문제를 고쳐도 그때 모습 그대로)
    """

    __tablename__ = "level_results"

    id: Mapped[int] = mapped_column(primary_key=True)
    academy_id: Mapped[int] = mapped_column(ForeignKey("academies.id"), index=True)
    test_id: Mapped[int] = mapped_column(ForeignKey("level_tests.id", ondelete="CASCADE"), index=True)
    student_id: Mapped[int | None] = mapped_column(ForeignKey("students.id", ondelete="SET NULL"), nullable=True, index=True)
    key: Mapped[str] = mapped_column(String(24), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(40))
    info: Mapped[str] = mapped_column(String(80), default="")  # 학교·학년 (학생이 적은 그대로)
    answers: Mapped[dict] = mapped_column(JSON, default=dict)
    report: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    score: Mapped[int | None] = mapped_column(Integer, nullable=True)
    level: Mapped[str] = mapped_column(String(30), default="")
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    test: Mapped["LevelTest"] = relationship()
    student: Mapped["Student | None"] = relationship()


class Passage(Base):
    """지문 보관함: 선생님이 한 번 넣은 지문을 저장해 두고 다른 자료를 만들 때 불러 씀.

    자료를 만들 때 넣은 지문은 자동으로 저장(같은 글이면 하나만). group: '고2 2학기 중간' 같은 분류.
    """

    __tablename__ = "passages"

    id: Mapped[int] = mapped_column(primary_key=True)
    academy_id: Mapped[int] = mapped_column(ForeignKey("academies.id"), index=True)
    teacher_id: Mapped[int | None] = mapped_column(ForeignKey("teachers.id"), nullable=True)
    title: Mapped[str] = mapped_column(String(160), default="")
    text: Mapped[str] = mapped_column(Text)
    source: Mapped[str] = mapped_column(String(120), default="")  # 출처: 교과서 3과, 2024 고2 3월 모의고사 20번 …
    group: Mapped[str] = mapped_column(String(80), default="", index=True)  # 분류
    text_hash: Mapped[str] = mapped_column(String(40), index=True)
    used: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, onupdate=now)


class SchoolTrend(Base):
    """학교 경향분석: 같은 학교(·학년) 기출 분석이 쌓이면 Gemini가 쓴 '출제 스타일 메모'.

    memo: {summary: [..], vocab: "..", grammar: [..], reading: "..", writing: "..", strategy: [..]}
    exam_ids: 메모를 쓸 때 본 기출 분석(ExamPaper) id 들 — 새 기출이 더해지면 '새로 쓰기' 안내
    """

    __tablename__ = "school_trends"
    __table_args__ = (UniqueConstraint("academy_id", "school_id", "grade"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    academy_id: Mapped[int] = mapped_column(ForeignKey("academies.id"), index=True)
    school_id: Mapped[int] = mapped_column(ForeignKey("schools.id"))
    grade: Mapped[str] = mapped_column(String(6), default="")
    memo: Mapped[dict] = mapped_column(JSON, default=dict)
    exam_ids: Mapped[list] = mapped_column(JSON, default=list)
    last_job_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, onupdate=now)

    school: Mapped["School"] = relationship()


class MockSet(Base):
    """동형 모의고사: 학교 기출 한 회(template)의 문항 구성 그대로, 새 범위 지문으로 새 시험지.

    passages: [{title, source, text}]  새 시험 범위 지문
    slots:    [{label, kind, points, type, stem, group, lead, passage_words, p}]  설계도 (template 문항 + 쓸 지문 번호 p)
    items:    [{label, kind, points, type, stem, passage, box, choices[], answer, answer_text, conditions, grading, explain, point, change, src, fixed}]
    """

    __tablename__ = "mock_sets"

    id: Mapped[int] = mapped_column(primary_key=True)
    academy_id: Mapped[int] = mapped_column(ForeignKey("academies.id"), index=True)
    teacher_id: Mapped[int | None] = mapped_column(ForeignKey("teachers.id"), nullable=True)
    title: Mapped[str] = mapped_column(String(120))
    school_id: Mapped[int | None] = mapped_column(ForeignKey("schools.id"), nullable=True)
    template_id: Mapped[int | None] = mapped_column(ForeignKey("exam_papers.id", ondelete="SET NULL"), nullable=True)
    options: Mapped[dict] = mapped_column(JSON, default=dict)
    passages: Mapped[list] = mapped_column(JSON, default=list)
    slots: Mapped[list] = mapped_column(JSON, default=list)
    items: Mapped[list] = mapped_column(JSON, default=list)
    warnings: Mapped[list] = mapped_column(JSON, default=list)
    status: Mapped[str] = mapped_column(String(10), default="waiting")
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    file_id: Mapped[int | None] = mapped_column(ForeignKey("stored_files.id"), nullable=True)
    key_file_id: Mapped[int | None] = mapped_column(ForeignKey("stored_files.id"), nullable=True)
    last_job_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, onupdate=now)

    teacher: Mapped["Teacher | None"] = relationship()
    school: Mapped["School | None"] = relationship()


class BankCart(Base):
    """문법뱅크 담은 문항 (선생님마다 하나). sets: 시험지 세트별 문항 id, concept: 개념 설명을 넣을 소분류 번호."""

    __tablename__ = "bank_carts"

    teacher_id: Mapped[int] = mapped_column(ForeignKey("teachers.id"), primary_key=True)
    ids: Mapped[list] = mapped_column(JSON, default=list)
    meta: Mapped[dict] = mapped_column(JSON, default=dict)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, onupdate=now)


class BankConcept(Base):
    """문법뱅크 소분류 개념 설명 (AI가 한 번 만들고 저장해 두고 다시 씀). body: {title, points[], examples[{en, ko}], tip}"""

    __tablename__ = "bank_concepts"

    sub_id: Mapped[str] = mapped_column(String(12), primary_key=True)
    body: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class BankQuestion(Base):
    """문법뱅크 문항 (모든 학원이 함께 쓰는 공용 자료, 선생님 화면에서만 열람).

    교재 원문 그대로 보관하므로 학원 내부 출제용입니다. 학생에게 직접 보내지 않습니다.
    """

    __tablename__ = "bank_questions"

    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    ord: Mapped[int] = mapped_column(Integer, index=True, default=0)  # 대분류·세부·난이도 정렬 순서
    cat: Mapped[str] = mapped_column(String(60), index=True)
    subcat: Mapped[str] = mapped_column(String(120), index=True, default="")
    level: Mapped[str] = mapped_column(String(4), index=True, default="중")
    book: Mapped[str] = mapped_column(String(80), index=True, default="")
    chapter: Mapped[str] = mapped_column(String(120), default="")
    unit: Mapped[str] = mapped_column(String(160), default="")
    no: Mapped[str] = mapped_column(String(12), default="")
    page: Mapped[int | None] = mapped_column(Integer, nullable=True)
    qtype: Mapped[str] = mapped_column(String(30), index=True, default="")
    instr: Mapped[str] = mapped_column(Text, default="")
    passage: Mapped[str] = mapped_column(Text, default="")
    stem: Mapped[str] = mapped_column(Text, default="")
    choices: Mapped[str] = mapped_column(Text, default="")
    answer: Mapped[str] = mapped_column(Text, default="")
    expl: Mapped[str] = mapped_column(Text, default="")
    src: Mapped[str] = mapped_column(String(20), index=True, default="")  # 교재 정답 / AI 풀이 / 해설 기반 / 확인 필요
    review: Mapped[str] = mapped_column(String(6), index=True, default="")  # 검수 상태: "" 미검수 / ok 정상 / fixed 고침 / del 삭제
    tier: Mapped[str] = mapped_column(String(4), default="")  # 학년 단계 g1(초등기초)~g7(고등) — bank/taxonomy.txt
    sub_id: Mapped[str] = mapped_column(String(12), default="")  # 소분류 번호 (G5-B-03)
    old_cat: Mapped[str] = mapped_column(String(60), default="")  # 재배치 전 원래 대분류 (규칙 다시 돌릴 때 기준)
    old_sub: Mapped[str] = mapped_column(String(400), default="")


class GrammarBook(Base):
    """교과서 목표어법 목록: 교과서(공통영어1 · 능률(민병천) 등) → 과 → 목표어법. 목표어법 칸에서 골라 넣음.

    lessons: [{"name": "1과", "points": ["관계대명사 what", "분사구문"]}, ...]
    """

    __tablename__ = "grammar_books"

    id: Mapped[int] = mapped_column(primary_key=True)
    academy_id: Mapped[int] = mapped_column(ForeignKey("academies.id"), index=True)
    subject: Mapped[str] = mapped_column(String(40), default="")  # 공통영어1 / 공통영어2 / 영어I …
    name: Mapped[str] = mapped_column(String(80), default="")  # 능률(민병천)
    lessons: Mapped[list] = mapped_column(JSON, default=list)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, onupdate=now)


class AppSecret(Base):
    """서버가 스스로 만들어 두는 값 (푸시 알림용 VAPID 키 등). 환경변수 대신 DB에."""

    __tablename__ = "app_secrets"

    key: Mapped[str] = mapped_column(String(60), primary_key=True)
    value: Mapped[str] = mapped_column(Text)


class PushSub(Base):
    """푸시 알림 받는 기기 하나 (학생 폰의 홈 화면 앱/브라우저)."""

    __tablename__ = "push_subs"

    id: Mapped[int] = mapped_column(primary_key=True)
    academy_id: Mapped[int] = mapped_column(ForeignKey("academies.id"), index=True)
    student_id: Mapped[int | None] = mapped_column(ForeignKey("students.id", ondelete="CASCADE"), nullable=True, index=True)
    endpoint: Mapped[str] = mapped_column(Text, unique=True)
    p256dh: Mapped[str] = mapped_column(String(200))
    auth: Mapped[str] = mapped_column(String(100))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


# ── 학습관리: 매일 기록 · 공지 · 학부모 앱 알림 ─────────────────────────────


class CareClassDay(Base):
    """반 하루 기록: 반 전체에 같은 숙제·시험·진도·다음 숙제. 학생 줄에 따로 적으면 그게 우선."""

    __tablename__ = "care_class_days"
    __table_args__ = (UniqueConstraint("class_id", "day"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    academy_id: Mapped[int] = mapped_column(ForeignKey("academies.id"), index=True)
    class_id: Mapped[int] = mapped_column(ForeignKey("class_groups.id"), index=True)
    day: Mapped[date] = mapped_column(Date, index=True)
    hw_name: Mapped[str] = mapped_column(String(120), default="")  # 오늘 검사한 숙제
    test_name: Mapped[str] = mapped_column(String(80), default="")  # 오늘 본 시험
    test_total: Mapped[float | None] = mapped_column(Float, nullable=True)  # 만점 (비우면 100)
    progress: Mapped[str] = mapped_column(Text, default="")  # 오늘 진도
    next_hw: Mapped[str] = mapped_column(Text, default="")  # 다음 숙제
    note: Mapped[str] = mapped_column(Text, default="")  # 반 전체 한마디 (학부모에게 보임)
    prog_items: Mapped[list] = mapped_column(JSON, default=list)  # 교재 목차로 고른 진도 [{"b": 교재id, "u": [단원 번호], "p": [시작쪽, 끝쪽]}]
    notified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, onupdate=now)


class CareRecord(Base):
    """학생 하루 기록. attend: 출/지/결, hw: O/△/X. progress·next_hw 가 비면 반 기록을 씀."""

    __tablename__ = "care_records"
    __table_args__ = (UniqueConstraint("student_id", "day"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    academy_id: Mapped[int] = mapped_column(ForeignKey("academies.id"), index=True)
    student_id: Mapped[int] = mapped_column(ForeignKey("students.id"), index=True)
    class_id: Mapped[int | None] = mapped_column(ForeignKey("class_groups.id"), nullable=True, index=True)
    day: Mapped[date] = mapped_column(Date, index=True)
    attend: Mapped[str] = mapped_column(String(2), default="")
    hw: Mapped[str] = mapped_column(String(2), default="")
    score: Mapped[float | None] = mapped_column(Float, nullable=True)
    progress: Mapped[str] = mapped_column(Text, default="")
    next_hw: Mapped[str] = mapped_column(Text, default="")
    comment: Mapped[str] = mapped_column(Text, default="")  # 학생별 선생님 코멘트
    prog_items: Mapped[list] = mapped_column(JSON, default=list)  # 이 학생만 따로 나간 교재 진도 (형식은 CareClassDay.prog_items)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, onupdate=now)


class CareNotice(Base):
    """공지: class_id 가 없으면 학원 전체."""

    __tablename__ = "care_notices"

    id: Mapped[int] = mapped_column(primary_key=True)
    academy_id: Mapped[int] = mapped_column(ForeignKey("academies.id"), index=True)
    class_id: Mapped[int | None] = mapped_column(ForeignKey("class_groups.id"), nullable=True)
    title: Mapped[str] = mapped_column(String(120))
    body: Mapped[str] = mapped_column(Text, default="")
    important: Mapped[bool] = mapped_column(Boolean, default=False)
    teacher_id: Mapped[int | None] = mapped_column(ForeignKey("teachers.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)

    class_group: Mapped[ClassGroup | None] = relationship()


class ParentPushSub(Base):
    """학부모 휴대폰의 알림 구독 (웹 푸시, /p/ 학부모 앱). 학생 한 명에 여러 대(엄마·아빠 폰) 가능.
    학생 숙제 알림용 push_subs 와 따로 둠 (숙제 알림이 학부모에게, 수업 기록 알림이 학생에게 가지 않게)."""

    __tablename__ = "parent_push_subs"

    id: Mapped[int] = mapped_column(primary_key=True)
    academy_id: Mapped[int] = mapped_column(ForeignKey("academies.id"), index=True)
    student_id: Mapped[int] = mapped_column(ForeignKey("students.id"), index=True)
    endpoint: Mapped[str] = mapped_column(Text)
    p256dh: Mapped[str] = mapped_column(String(200))
    auth: Mapped[str] = mapped_column(String(100))
    device: Mapped[str] = mapped_column(String(40), default="")  # 아이폰 / 안드로이드 / PC
    fails: Mapped[int] = mapped_column(Integer, default=0)
    last_ok_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class PushLog(Base):
    """알림 보낸 기록. status: sent(한 대 이상 받음) / fail / none(앱 알림을 안 켬)."""

    __tablename__ = "push_logs"

    id: Mapped[int] = mapped_column(primary_key=True)
    academy_id: Mapped[int] = mapped_column(ForeignKey("academies.id"), index=True)
    student_id: Mapped[int | None] = mapped_column(ForeignKey("students.id"), nullable=True, index=True)
    kind: Mapped[str] = mapped_column(String(10), default="")  # record / notice / test
    title: Mapped[str] = mapped_column(String(120), default="")
    body: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(6), default="")
    devices: Mapped[int] = mapped_column(Integer, default=0)
    error: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)

    student: Mapped[Student | None] = relationship()


class CareBook(Base):
    """교재(학습자료): 목차(units)를 저장해 두고 매일 기록에서 단원을 눌러 진도를 넣음. mode: unit(목차) / page(쪽수)."""

    __tablename__ = "care_books"

    id: Mapped[int] = mapped_column(primary_key=True)
    academy_id: Mapped[int] = mapped_column(ForeignKey("academies.id"), index=True)
    title: Mapped[str] = mapped_column(String(120))
    publisher: Mapped[str] = mapped_column(String(60), default="")
    mode: Mapped[str] = mapped_column(String(6), default="unit")
    units: Mapped[list] = mapped_column(JSON, default=list)  # ["1강 Gateway", "2강 ...", ...]
    total_pages: Mapped[int | None] = mapped_column(Integer, nullable=True)
    color: Mapped[str] = mapped_column(String(9), default="#7FB3E6")
    category: Mapped[str] = mapped_column(String(10), default="")  # reading / grammar / writing / '' (기타)
    note: Mapped[str] = mapped_column(Text, default="")  # 리포트에 같이 보이는 설명
    show: Mapped[bool] = mapped_column(Boolean, default=True)  # 학부모 화면·리포트에 보이기
    has_cover: Mapped[bool] = mapped_column(Boolean, default=False)
    cover: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True, deferred=True)  # 표지 (JPEG, 작게 줄여 저장)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class CareBookUse(Base):
    """교재를 반(class_id) 또는 학생 한 명(student_id)에게 연결. done 이면 끝낸 교재."""

    __tablename__ = "care_book_uses"

    id: Mapped[int] = mapped_column(primary_key=True)
    academy_id: Mapped[int] = mapped_column(ForeignKey("academies.id"), index=True)
    book_id: Mapped[int] = mapped_column(ForeignKey("care_books.id", ondelete="CASCADE"), index=True)
    class_id: Mapped[int | None] = mapped_column(ForeignKey("class_groups.id"), nullable=True, index=True)
    student_id: Mapped[int | None] = mapped_column(ForeignKey("students.id"), nullable=True, index=True)
    done: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)

    book: Mapped[CareBook] = relationship()
    class_group: Mapped[ClassGroup | None] = relationship()
    student: Mapped[Student | None] = relationship()


class CarePhoto(Base):
    """수업 사진. 올리면 임시 보관(학생 없음) → 학생·날짜를 정하면 학부모 화면·리포트에 보임. 무료 서버 디스크가 지워지므로 DB에 작게 줄여 저장."""

    __tablename__ = "care_photos"

    id: Mapped[int] = mapped_column(primary_key=True)
    academy_id: Mapped[int] = mapped_column(ForeignKey("academies.id"), index=True)
    day: Mapped[date | None] = mapped_column(Date, nullable=True, index=True)
    memo: Mapped[str] = mapped_column(Text, default="")
    data: Mapped[bytes] = mapped_column(LargeBinary, deferred=True)  # 긴 변 1600px JPEG (목록에선 안 읽음)
    thumb: Mapped[bytes] = mapped_column(LargeBinary, deferred=True)  # 긴 변 480px JPEG
    width: Mapped[int] = mapped_column(Integer, default=0)
    height: Mapped[int] = mapped_column(Integer, default=0)
    teacher_id: Mapped[int | None] = mapped_column(ForeignKey("teachers.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class CarePhotoStudent(Base):
    __tablename__ = "care_photo_students"
    __table_args__ = (UniqueConstraint("photo_id", "student_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    photo_id: Mapped[int] = mapped_column(ForeignKey("care_photos.id", ondelete="CASCADE"), index=True)
    student_id: Mapped[int] = mapped_column(ForeignKey("students.id", ondelete="CASCADE"), index=True)


class CareUploadToken(Base):
    """QR 사진 올리기: 로그인 없이 휴대폰에서 올릴 수 있는 2시간짜리 주소 /up/{token}."""

    __tablename__ = "care_upload_tokens"

    token: Mapped[str] = mapped_column(String(24), primary_key=True)
    academy_id: Mapped[int] = mapped_column(ForeignKey("academies.id"), index=True)
    teacher_id: Mapped[int | None] = mapped_column(ForeignKey("teachers.id"), nullable=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class CareReport(Base):
    """월간(기간) 학습 리포트. 숫자(출석·숙제·시험·진도·사진)는 열 때마다 기록에서 다시 계산하고, 코멘트만 저장.
    status: draft(작성 중, 학부모가 못 봄) / public(공개)."""

    __tablename__ = "care_reports"

    id: Mapped[int] = mapped_column(primary_key=True)
    academy_id: Mapped[int] = mapped_column(ForeignKey("academies.id"), index=True)
    student_id: Mapped[int] = mapped_column(ForeignKey("students.id", ondelete="CASCADE"), index=True)
    class_id: Mapped[int | None] = mapped_column(ForeignKey("class_groups.id"), nullable=True, index=True)
    title: Mapped[str] = mapped_column(String(80))
    start: Mapped[date] = mapped_column(Date)
    end: Mapped[date] = mapped_column(Date)
    grade: Mapped[str] = mapped_column(String(10), default="")  # 총평 등급 (A+, 매우 좋음 등)
    summary: Mapped[str] = mapped_column(String(300), default="")  # 총평 한 줄
    strength: Mapped[str] = mapped_column(Text, default="")  # 잘하는 점
    goal: Mapped[str] = mapped_column(Text, default="")  # 앞으로의 목표
    message: Mapped[str] = mapped_column(Text, default="")  # 선생님 한마디
    status: Mapped[str] = mapped_column(String(8), default="draft")
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    notified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    viewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)  # 학부모가 처음 연 때
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, onupdate=now)

    student: Mapped[Student] = relationship()
    class_group: Mapped[ClassGroup | None] = relationship()


class Briefing(Base):
    """설명회 자료 한 벌. kind: exam(학교별 시험대비) / academy(학원 입학·신규) / season(학기·시즌).
    inputs: 만들 때 고른 것·메모, slides: 슬라이드 목록 (briefing/spec.py), data: 그래프·표 데이터 (키 → 내용)."""

    __tablename__ = "briefings"

    id: Mapped[int] = mapped_column(primary_key=True)
    academy_id: Mapped[int] = mapped_column(ForeignKey("academies.id"), index=True)
    teacher_id: Mapped[int | None] = mapped_column(ForeignKey("teachers.id"), nullable=True)
    kind: Mapped[str] = mapped_column(String(10), default="exam")
    title: Mapped[str] = mapped_column(String(120), default="설명회")
    inputs: Mapped[dict] = mapped_column(JSON, default=dict)
    slides: Mapped[list] = mapped_column(JSON, default=list)
    data: Mapped[dict] = mapped_column(JSON, default=dict)
    status: Mapped[str] = mapped_column(String(10), default="making")  # making | done | failed
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    last_job_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, onupdate=now)


class FinalSet(Base):
    """직전대비 본문 숙지 확인 테스트. passages: [{title, text, status, error, data(final.clean 결과)}]
    options: {level, stages[], key_file_id}"""

    __tablename__ = "final_sets"

    id: Mapped[int] = mapped_column(primary_key=True)
    academy_id: Mapped[int] = mapped_column(ForeignKey("academies.id"), index=True)
    teacher_id: Mapped[int | None] = mapped_column(ForeignKey("teachers.id"), nullable=True)
    title: Mapped[str] = mapped_column(String(120))
    options: Mapped[dict] = mapped_column(JSON, default=dict)
    passages: Mapped[list] = mapped_column(JSON, default=list)
    file_id: Mapped[int | None] = mapped_column(ForeignKey("stored_files.id"), nullable=True)
    last_job_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, onupdate=now)

    teacher: Mapped["Teacher | None"] = relationship()


class ReadingSet(Base):
    """구조 독해 워크시트 (초등 끊어 읽기 / 중등 구조 독해 / 고등 논리 독해).
    passages: [{title, text, status, error, data(reading.clean 결과)}], options: {level, key_file_id}"""

    __tablename__ = "reading_sets"

    id: Mapped[int] = mapped_column(primary_key=True)
    academy_id: Mapped[int] = mapped_column(ForeignKey("academies.id"), index=True)
    teacher_id: Mapped[int | None] = mapped_column(ForeignKey("teachers.id"), nullable=True)
    title: Mapped[str] = mapped_column(String(120))
    options: Mapped[dict] = mapped_column(JSON, default=dict)
    passages: Mapped[list] = mapped_column(JSON, default=list)
    file_id: Mapped[int | None] = mapped_column(ForeignKey("stored_files.id"), nullable=True)
    last_job_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, onupdate=now)

    teacher: Mapped["Teacher | None"] = relationship()


class Essay(Base):
    """에세이 첨삭 한 편. options: {grade, lang, topic, sections[], photos[StoredFile id]}
    text: 받아쓴 학생 글, data: essay.clean 결과, status: waiting|reading|making|done|failed"""

    __tablename__ = "essays"

    id: Mapped[int] = mapped_column(primary_key=True)
    academy_id: Mapped[int] = mapped_column(ForeignKey("academies.id"), index=True)
    teacher_id: Mapped[int | None] = mapped_column(ForeignKey("teachers.id"), nullable=True)
    title: Mapped[str] = mapped_column(String(120))
    student_name: Mapped[str] = mapped_column(String(60), default="")
    options: Mapped[dict] = mapped_column(JSON, default=dict)
    text: Mapped[str] = mapped_column(Text, default="")
    data: Mapped[dict] = mapped_column(JSON, default=dict)
    status: Mapped[str] = mapped_column(String(20), default="waiting")
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    file_id: Mapped[int | None] = mapped_column(ForeignKey("stored_files.id"), nullable=True)
    last_job_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # 숙제로 낸 라이팅이면: 학생·숙제·할 일 번호 (options 에 writing_id, task, draft, released)
    student_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    homework_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, onupdate=now)

    teacher: Mapped["Teacher | None"] = relationship()


class WritingSet(Base):
    """라이팅 구조: 지문 하나 → 의견 글 스캐폴딩. data: writing.clean 결과, options: {key_file_id, topic}"""

    __tablename__ = "writing_sets"

    id: Mapped[int] = mapped_column(primary_key=True)
    academy_id: Mapped[int] = mapped_column(ForeignKey("academies.id"), index=True)
    teacher_id: Mapped[int | None] = mapped_column(ForeignKey("teachers.id"), nullable=True)
    title: Mapped[str] = mapped_column(String(120))
    grade: Mapped[str] = mapped_column(String(4), default="m2")
    passage: Mapped[str] = mapped_column(Text, default="")
    data: Mapped[dict] = mapped_column(JSON, default=dict)
    options: Mapped[dict] = mapped_column(JSON, default=dict)
    status: Mapped[str] = mapped_column(String(20), default="waiting")
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    file_id: Mapped[int | None] = mapped_column(ForeignKey("stored_files.id"), nullable=True)
    last_job_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, onupdate=now)

    teacher: Mapped["Teacher | None"] = relationship()


class HomeworkPlan(Base):
    """단어 숙제 자동 일정: 정한 요일·시각마다 단어장의 다음 Day(+복습 Day)로 숙제를 자동으로 냄.
    made: {"0": {"hid": 숙제 id, "date": "YYYY-MM-DD"}, ...}  (회차 번호는 0부터)"""

    __tablename__ = "homework_plans"

    id: Mapped[int] = mapped_column(primary_key=True)
    academy_id: Mapped[int] = mapped_column(ForeignKey("academies.id"), index=True)
    teacher_id: Mapped[int | None] = mapped_column(ForeignKey("teachers.id"), nullable=True)
    title: Mapped[str] = mapped_column(String(120))
    list_id: Mapped[int] = mapped_column(ForeignKey("word_lists.id", ondelete="CASCADE"))
    class_ids: Mapped[list] = mapped_column(JSON, default=list)
    weekdays: Mapped[list] = mapped_column(JSON, default=list)  # 0=월 … 6=일
    start_date: Mapped[str] = mapped_column(String(10))
    hour: Mapped[int] = mapped_column(Integer, default=7)
    start_unit: Mapped[int] = mapped_column(Integer, default=0)  # 몇 번째 Day 부터 (0부터)
    gap: Mapped[int] = mapped_column(Integer, default=2)  # 복습: 몇 회차 전 Day (0이면 복습 없음)
    settings: Mapped[dict] = mapped_column(JSON, default=dict)  # stages, mode, pass, due
    made: Mapped[dict] = mapped_column(JSON, default=dict)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)

    teacher: Mapped["Teacher | None"] = relationship()
    word_list: Mapped["WordList"] = relationship()


class CoachPlan(Base):
    """맞춤 대비 플랜 한 건 (학생 한 명 · 시험 한 회).
    options: {photos[StoredFile id], weeks, memo, passages[{title,text}], parent_file_id, variant_id}
    data: {items[{n,type,points,result,student,answer,topic}], stats, plan, score}, status: waiting|reading|making|done|failed"""

    __tablename__ = "coach_plans"

    id: Mapped[int] = mapped_column(primary_key=True)
    academy_id: Mapped[int] = mapped_column(ForeignKey("academies.id"), index=True)
    teacher_id: Mapped[int | None] = mapped_column(ForeignKey("teachers.id"), nullable=True)
    student_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    student_name: Mapped[str] = mapped_column(String(60), default="")
    title: Mapped[str] = mapped_column(String(120))
    options: Mapped[dict] = mapped_column(JSON, default=dict)
    data: Mapped[dict] = mapped_column(JSON, default=dict)
    status: Mapped[str] = mapped_column(String(20), default="waiting")
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    file_id: Mapped[int | None] = mapped_column(ForeignKey("stored_files.id"), nullable=True)
    last_job_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, onupdate=now)

    teacher: Mapped["Teacher | None"] = relationship()
