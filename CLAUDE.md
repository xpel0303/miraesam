# 미래샘 영어연구소 사이트 — 작업 안내 (Claude Code용)

학원 통합 사이트(수업 자료 만들기·기출 분석·학생 리포트·숙제·문법뱅크). 기능별 설명은 README.md.
사용자(미래샘 원장님)와는 **한국어**로, 쉬운 말로 이야기합니다. 결과는 바로 쓸 수 있게.

## 어디에 있나
- 코드: GitHub `xpel0303/miraesam` (main 브랜치에 바로 올림)
- 서버: Render 웹 서비스 `miraesam` (https://miraesam.onrender.com, 무료 요금제 512MB, 싱가포르)
  - 지금은 GitHub main 에 올리면 **자동 배포(Auto-Deploy)** 됨 (12/8 확인). 안 되면 대시보드 → Manual Deploy → Deploy latest commit
- DB: Neon Postgres (주소는 Render 환경변수 `DATABASE_URL`에만 있음)

## 꼭 지킬 것
- 비밀번호·DB 주소·API 키는 Claude가 입력하거나 저장하지 않음. 필요하면 원장님이 직접 로그인/붙여넣기.
- Render 환경변수는 건드리지 않음.
- 교재·시험지 원문(저작권 있는 지문/문항)은 공개 저장소에 올리지 않음. 문법뱅크 문항은 DB에만.
- 배포하면 서버가 다시 켜지면서 돌던 작업이 처음부터 재시도됨 (최대 3번, `jobs.MAX_ATTEMPTS`). 긴 작업이 돌 때는 배포를 미룸.
- 커밋 메시지 끝에 공동 작성 표시 줄을 붙임.

## 구조
- 보안(원장님 12/16): `app/throttle.py`(서버 메모리) — 선생님 로그인 아이디·IP 별 15분에 5번 틀리면 잠금(`auth.login`), 학생 /s/ 아래 404 가 한 IP 에서 15분에 20번이면 잠금(`main.student_code_guard`). Render(`RENDER=true`)에서는 세션 쿠키 https 전용. 새 학원 만들기는 학원이 하나도 없을 때나 원장 로그인 상태에서만(`auth.signup`), 초대 코드 틀림 IP 별 15분 10번 잠금, 새 PIN 6~8자리(로그인 때 짧은 PIN 이면 바꾸라고 알림), 문법뱅크 관리(가져오기·내보내기·재배치·채우기)는 첫 학원 원장만(`web.bank_admin`), 월간 리포트 AI 코멘트는 학생 이름을 ○○ 로 바꿔 보냄.
- FastAPI + Jinja2 + SQLAlchemy(Postgres), PDF는 WeasyPrint(별도 프로세스, `app/pdf.py`), 워드는 `app/docx_builders.py`.
- 오래 걸리는 일은 작업 대기열: `app/jobs.py` (`@job_handler("이름")`, `enqueue(...)`, `ctx.step(글, 진행률)`, `ctx.gemini()`), 처리기는 `app/handlers/*.py`.
- AI: Gemini, `app/llm.py` `generate(key, prompt, system=, model=, json_mode=True)`. 선생님별 키.
- **Gemini 중계 서버** (`relay/`, Render 무료 웹 서비스 `miraesam-gemini`, 오리건): Google 이 싱가포르 서버를 'User location is not supported'로 막아서(12/3) 만듦. `llm._post` 가 막힘을 보면 6시간 동안 `RELAY`(https://miraesam-gemini.onrender.com)로 보냄. 중계는 generativelanguage.googleapis.com 으로만 넘기고 키는 저장 안 함. Root Directory `relay`, 시작 `uvicorn app:app --host 0.0.0.0 --port $PORT`.
- 새 컬럼은 `app/db.py` 의 `ADDED_COLUMNS` 에 추가(시작할 때 자동 ALTER). 새 테이블은 `create_all`.
- 메뉴/기능 목록: `app/features.py`. 라우트: `app/routes/*.py`, 화면: `app/templates/<기능>/`, PDF: `app/templates/pdf/`.

## 로컬에서 돌려 보기
- Postgres 하나 띄우고 `DATABASE_URL=postgresql://... FAKE_LLM=1 uvicorn app.main:app --port 8766`
- `FAKE_LLM=1` 이면 `app/devfake.py` 가 시스템 프롬프트 글귀로 골라 가짜 답을 돌려줌 (새 AI 기능엔 가짜 답도 추가).
- 스크립트에서 `render_pdf` 를 부르면 `if __name__ == "__main__":` 안에서 (spawn 때문).
- 고친 뒤 최소 확인: `python3 -c "import app.main"`.

## DB 사용 시간 주의 (Neon 무료 100 CU-시간/달)
- 12/24 한도 초과로 DB 가 다음 달까지 멈춤. 원인: 작업 대기열이 2초마다·keepalive 가 4분마다·알림 루프가 5분마다 DB 를 봐서 Neon 이 잠들지 못함(5분 동안 쿼리가 없어야 잠듦).
- 고친 것: `jobs._worker` 는 작업이 없으면 10분(`IDLE_POLL`)에 한 번만 보고 새 작업은 `enqueue` 의 `_wake` 로 바로 깨움, `_keepalive` 는 DB 대신 메모리(`_active`·`_last_job`)로 판단, `push._reminder_loop` 는 30분마다. **새 백그라운드 루프를 만들 때 몇 분마다 DB 를 보게 하지 말 것.**

## 메모리 주의 (Render 512MB)
- 흐름분석 PDF: 감자꽃 글꼴은 KS X 1001 2350자로 줄인 것(`static/fonts/gamja-korean.woff2`), 크기 맞추기는 그림 대신 같은 크기 SVG 자리표시, 렌더는 조각(chunk)으로.

## 기능별 메모
- **단어장** (`app/vocab`): 실전형 시험지(객관식+주관식, 정답지 따로), 지문별 시험지/페이지, 단어 수 제한 없음(MAX_WORDS 3000).
- **기본 단어장** (`word_lists.is_base`, `vocab/base_import.py`, /vocab/base): 원장님 단계별 교재 단어장 엑셀(.xlsx/.zip, '단어장' 시트 Day|번호|표제어|품사|뜻|교과서 예문)을 올리면 단어장 맨 위 '📚 기본 단어장' 카드로. Day → 단어 src('Day 01')라 시험지·숙제의 지문별 고르기가 Day 고르기가 됨. 같은 제목이면 단어만 바꿈. 엑셀(교과서 예문)은 저장소에 넣지 않음(DB에만).
- **사이트 내장 기본 단어장** (`app/vocab/builtin/`, 서버 시작 때 `seed_background` 가 학원마다 넣음, 레벨테스트 기본 시험지처럼): `suneung1200.json` 수능 영어 어휘 1200 (고등 · 30일, 하루 40단어, Day 01~30 = src, 뜻·syn·ant) — 원장님 소책자 PDF(12/14, 교육부 기본 어휘 목록 기준)에서 뽑음. WordList.source_kind = 버전('builtin1'), 버전 올리면 단어 새로 바꿈, 선생님이 같은 이름으로 직접 올린 건 안 건드림. 기본 단어장 엑셀 올리기도 동의어·유의어/반의어 칸을 syn·ant 로 읽음.
- **지문 한쪽 정리 디자인** (`pdf/summary.html`): options.style — 'navy'(스타일 1, 사이트 톤 남색+주황, Jua 제목, 새로 만들 때 기본) / 'pink'(스타일 2, 예전 분홍, style 없는 옛 자료). 만들기·결과 화면에서 고르고 'PDF 다시 만들기'(AI 다시 안 돌림). 원장님 요청 12/8.
- **흐름분석** (`app/flow`): 왼쪽 한글 분류·구조 도식 + 오른쪽 4컷 만화, A4 가로 한 지문 한 쪽, 감자꽃 글꼴, `**하이라이트**`.
- **단어 숙제 (클래스카드식)**: 숙제 만들 때 단어 퀴즈에 학습 단계 선택(`homework/spec.py` `STAGE_SETS`). 학생은 암기(카드)·리콜(뜻 고르기)·스펠(철자)·매칭 게임·테스트를 순서 없이. 진행은 `homework_results.stages`, 화면 `student/hw_vocab*.html`, 같은 숙제 친구들 순위(게임 기록·테스트 점수).
- **단어 숙제 자동 일정** (`homework/plan.py`, `routes/hwplan.py` /homework/plans, 표 `homework_plans`, 화면 `hwplan/`): 단어장 + 반 + 요일 + 시각 + 시작 Day + 복습 간격(gap, 기본 2: 3회 = Day3+Day1, 한 칸에 섞음). 회차 r: 새 = units[start+r], 복습 = units[start+r-gap], 끝난 뒤 gap회 더(복습만). `catch_up()` 이 시각 지난 회차를 숙제로 냄(made에 회차→{hid,date}) — push 루프(5분마다)·학생 홈·숙제 화면·일정 화면에서 불림(무료 서버가 잠들어도 깨면 따라잡음, 알림은 오늘 회차만). 멈춤/다시 시작(settings.resume 이후 날짜로), 이미 시작하면 단어장·시작 Day·gap·시작일 고정. 숙제 화면 '📅 단어 숙제 자동 일정'. 테스트 방식(원장님 12/15): `QUIZ_MODES` 에 `sent_mc`(예문 빈칸 고르기)·`mix_mc`(뜻 고르기+예문 빈칸 반반, 새 일정 기본) — 문항마다 `q['m']`, 예문 없는 단어는 뜻 고르기. 예문 방식으로 저장하면 `_need_examples` 가 예문 없는(또는 단어가 안 들어간) 단어를 vocab_build 로 채움(채우기는 빈 칸만, 있던 syn·ant 유지). '틀린 단어는 맞을 때까지'(settings.retry → task.retry): 전체 시험 뒤 틀린 번호를 `homework_results.stages.left` 에, 다시 들어오면 그 단어만(`build_quiz(only=)`, form retry=1), left 가 비면 완료(통과 점수 대신, best 는 첫 전체 시험 점수) — `student._record_retry`, `hspec.retry_left`. 일정 고치기 '이미 낸 숙제에도 새 설정 적용'(`_apply_issued`, 받는 학생·테스트 방식, 다 한 학생은 그대로). 반 안에서 학생 고르기(원장님 12/16): settings.students → 회차 숙제 options.students (`homework/_pick_students.html` 그대로 씀).
- **홈 화면 앱(PWA)**: `routes/pwa.py`(manifest·sw.js), `templates/_pwa_head.html`·`_pwa_install.html`, 아이콘 `static/icons/`. 서비스 워커는 저장 안 함(늘 서버에서) → 배포하면 앱도 바로 바뀜. 학생 화면에서 설치하면 '미래샘 숙제'(그 학생 코드로 시작), 선생님 화면에서 설치하면 '미래샘 교사' — 한 폰에 둘 다 깔 수 있음.
- **앱 이름·아이콘 = 학원 것** (`app/pwa_brand.py`, Jinja 전역 `pwa_brand`): 앱 이름은 학원 이름(선생님 '○○ 교사', 학생 '○○ 숙제', 학부모 '○○ 학생이름'), 아이콘은 설정 '휴대폰 앱 아이콘'(`academies.app_icon`, DB에만) → 없으면 학원 로고 → 없으면 미래샘. `/app-icon/{학원id}-{크기}.png` 가 정사각 PNG로 그림. 선생님 앱 manifest 는 `?a=학원id`. 지금 앱 아이콘은 원장님이 고른 ARA DNA 로고(DB에만).
- **학원 브랜드 화면**: 선생님 화면 왼쪽 위 = 학원 로고(`academies.logo`, 없으면 앱 아이콘) + 학원 이름, 미래샘은 메뉴 맨 아래 'powered by 미래샘 영어연구소'로 작게. `web.render` 가 선생님 화면에서 APP_NAME 을 학원 이름으로 바꿔 탭 제목도 학원 이름.
- **학생 완전 삭제** (원장님 12/16, 학생 명단 고치기 칸 '완전 삭제', `roster.delete_student`): 숙제·시험·퀴즈 결과, 학습관리 기록·교재 연결·사진 연결·리포트, 학생/학부모 알림 연결·알림 기록, 에세이와 그 사진·PDF 삭제, 레벨테스트 결과는 학생 연결만 끊음, 형제 묶음에 한 명 남으면 풀기. 퇴원은 그대로.
- **선생님 계정 지우기** (설정 선생님 표, `/settings/teachers/{id}/delete`, 원장만): 다른 표의 teacher_id 는 NULL 로(bank_carts 는 삭제), 자료·숙제는 남음.
- **선생님 권한** (`teachers.perms`, `Teacher.can(key)`, `features.PATHS`/`feature_of`): 설정 '선생님 권한'에서 선생님마다 열 메뉴(기능 key)를 고름. None=전부, 원장은 늘 전부. 새로 합류한 선생님은 기본 ['care'](학습관리만). `current_teacher` 가 주소로 기능을 찾아 막고(`NoPermission` → `no_permission.html` 403), 메뉴·첫 화면은 Jinja 테스트 `allowed` 로 거름. 학습관리(care) = /care·/homework·/reports·/up/.
- **선생님 초대 링크** `/join/{invite_code}` (`join.html`): 학원 아이콘·이름 보이는 가입 화면 → 가입하면 `/?app=1` 로 가서 앱 설치 띠를 꼭 띄움. 설정 '선생님' 칸에 링크 복사·카톡 문구 복사.
- **숙제 푸시 알림**: `app/push.py` (pywebpush). VAPID 키는 처음 쓸 때 만들어 DB `app_secrets`에 저장(환경변수 X). 기기는 `push_subs`. 숙제 내면 반 학생에게, 마감 전날 17~22시에 안 한 학생에게 1번(`options.reminded`), 숙제 화면 '안 한 학생에게 알림 보내기'. 학생 홈 '🔔 숙제 알림' 카드. 아이폰은 홈 화면 앱에서만.
- **메뉴(학원 관리)**: 학생 명단 → 학습관리(숙제·시험 결과(/reports, 옛 '학생·반 리포트')는 학습관리 안의 탭, `care/_tabs.html`) → 레벨테스트. 숙제 화면도 메뉴는 학습관리로 표시.
- **변형문제 유형** (`app/variant/spec.py`): 객관식 25개(`MC_TYPES`, 주제~연결어 2빈칸) + 서술형 3개. 새 유형(빈칸 단어/문장·함축·영영풀이·내용일치 4종·목적·심경·지칭·어법 분석·옳은 문장·연결어 2빈칸)은 `view()`→`_view_new` 하나로 PDF·워드·온라인·숙제에 그려짐. '영영풀이 오류 찾기'=옛 `definition`, 옛 `match`는 `LEGACY_TYPES`(새로 못 고름). 만들기 화면은 유형 칸마다 체크 + −/+ 문항 수(유형별 전체 개수) → `plan_counts` 로 지문에 고르게 배정, options `counts`·`shuffle`·`plan`(mode는 늘 'mix'), '지문 순서대로/섞어서'. '전체 문항 수만 정하고 유형은 랜덤'(count_mode=total) → `plan_total`, options `total`. 정답 번호: 만든 뒤 `balance_answers` 가 같은 유형끼리 보기 순서를 바꿔 ①~⑤ 고르게(SWAP_TYPES), 밑줄형(MARK_ANSWER_TYPES)은 AI에게 정답 위치를 랜덤으로 지정. 결과 화면 '정답 번호 고르게 섞기'(/variant/{id}/balance).
- **어법 분석 옳은 것** (12/10): 유형 `gram_explain_ok` '어법 분석 (옳은 설명 찾기)' — 밑줄 ⓐ~ⓔ 설명 중 옳은 것 1개(marks[].wrong=true 가 정답 표시), 나머지 4개는 fix(바른 설명) 필수, 정답지엔 틀린 설명마다 바른 설명. 기존 `gram_explain` 은 '틀린 설명 찾기'.
- **변형·어법 숙제 문제 보이기**: 숙제 만들 때 '문제도 보여 주기'(기본 켬, 숙제 고치기에서도 켜고 끔) → `homework/spec.py` `variant_questions`/`grammar_questions` 가 PDF와 같은 틀(`pdf/_variant_q.html` `vq`, `pdf/_grammar_q.html` `gq`)로 문항 HTML을 만들어 items[].q.html 에 복사(정답 없음). 학생 화면 `student/hw_omr.html` `.sqh`.
- **숙제 학생 고르기**: 반 안에서 일부만 → `homework.options.students`(비면 반 전체), 판단은 `homework/spec.py` `for_student`. 학생 화면·교사 표·레벨테스트·푸시 모두 이걸로 거름. 고르기 화면 `homework/_pick_students.html`.
- **설명회 자료** (`app/briefing/spec.py`·`pptx_build.py`, `routes/briefing.py`, `handlers/briefing.py`, 표 `briefings`): 종류 exam/academy/season, 데이터(`spec.facts`) + 메모 → Gemini(SYSTEM '설명회 슬라이드', devfake 있음) → slides JSON. 그래프·표 숫자는 `data` 키로 실제 데이터에서 채움(`clean_slide`). 화면·발표·PDF는 같은 `templates/briefing/_slides.html`(1280×720), PDF 틀 `pdf/briefing.html`, PowerPoint는 python-pptx(requirements 추가). 오른쪽 위 로고 = 학원 로고(`academies.logo`) 있으면 그것, 없으면 미래샘(`logo-word.png`) — 슬라이드 `brand()`, pptx `logo_png`/`_brand`, 학부모 화면·리포트도 같음.
- **교과 연계 찾기** (`app/curriculum/`): 원장님이 준 2022 개정 사회·과학 단원 정리 `data.md`(63단원)를 읽어 Gemini가 지문과 가까운 단원 1~3개 고름(`/api/curriculum`, SYSTEM '교과 연계 분석가', devfake 있음). 지문 칸 위 '📚 교과 연계 찾기' 버튼(app.js) — 누를 때만 돎, '제목에 [통합과학 2 Ⅱ] 붙이기'.
- **기출 분석 카드뉴스** (`app/exam/insight.py`, 작업 `exam_insight`, PDF 틀 `pdf/exam_cards.html`·`exam_poster.html`·`_exam_style.html`): 원장님 요청(12/1) — 난이도·예상 1등급 컷(5등급제)·지문 출처·등급을 가른 문항·어휘 수준·학원 모의고사 적중·다음 시험 보완을 1080×1350 카드(PNG·zip·PDF)와 한 장 요약 PNG로. 숫자(배점·문항 수·적중 개수)는 코드가, 판단·글은 Gemini(SYSTEM '기출 분석 카드뉴스', devfake 있음). 적중 = 고른 동형 모의고사(MockSet) 지문과 낱말 겹침 45% 이상, 0개면 적중 카드 뺌. 시험지 다 읽으면 자동으로 돎, 기출 화면 '📊 분석 카드뉴스'에서 모의고사·메모 고르고 다시/'그림만 다시'. 결과는 `exam_papers.meta.insight`·`insight_files`.
- **동형 모의고사 지문 수**: `mock/spec.py` `MAX_PASSAGES = 100`(원장님 요청 12/1). 지문이 지문 묶음보다 많으면 `plan_prompt` 가 범위 전체에서 고르게 고르라고 하고, 실패하면 `default_plan` 이 건너뛰며 배정. 단독 문항 프롬프트엔 지문을 고르게 20개만. 만들기 화면 '목표 어법'(options.grammar, 지문별 p_grammar → passage.grammar, `GRAMMAR_RULE`)과 '추가 지시사항'(options.note → `note_lines`, 지문 배정 프롬프트에도). 시험지 머리: 선생님이 제목을 적었으면 그 제목(`_paper_head` t1, t2 없음), 자동 제목일 때만 '본뜬 기출 이름 + 동형 모의시험 N회'. 결과 화면 '🔁 이 지문으로 다른 동형 모의고사' → /mock/new?from=id (지문·어법·지시·범위 채워 둠).
- **기출 배점**: 학교 시험은 늘 100점 만점. 못 읽은 배점은 `exam/spec.py` `fill_points` 가 (100 − 읽은 배점) ÷ 빈 문항 수로 채움(points_est). 읽기 끝날 때 저장 + 분석지·경향분석·설명회·기출 화면 통계에서도 적용.
- **직전대비** (`app/final/__init__.py`, `routes/final.py`, `handlers/final.py` `final_build`/`final_render`, 표 `final_sets`, PDF `pdf/final.html` part=test/key): 본문 숙지 확인 테스트 5단계(단어 20·내용 18·핵심 표현 21·문장 구조 25·글 전체 16 = 100). 지문마다 Gemini 한 번(SYSTEM '직전대비', devfake 있음) → `clean()` 이 본문과 맞는지 검사(단어가 본문에 있나, 빈칸 답이 그 문장에 있나, 어법 오류가 실제로 바뀌었나). 3단계 빈칸 문장 위에 그 문장 우리말 해석(translations, 원장님 요청 12/2). 순서·문장 넣기는 코드가 본문 문장으로 직접 만듦(6문장 이상). 단계 고르기는 AI 다시 안 돌리고 PDF만 다시.
- **구조 독해 워크시트** (`app/reading/__init__.py`, `routes/reading.py` /reading, `handlers/reading.py` `reading_build`/`reading_render`, 표 `reading_sets`, PDF `pdf/reading.html` part=test/key): 원장님 요청(12/8, 12/21 학년 표시 빼기: 이름 '기초·끊어 읽기 / 중급·구조 독해 / 심화·논리 독해', who 빈칸, PDF 머리에 학년 없음) — 스킬 3종(miraesaem-elementary-chunk-reading / middle-structure-reading / high-logic-reading)을 사이트로. 지문 + 수준(elem 끊어 읽기·mid 구조 독해·high 논리 독해) → 지문마다 Gemini 한 번(SYSTEM '미래샘 영어연구소 양식', devfake 있음). 문장 번호는 코드가 붙이고 `clean()` 이 번호·본문 일치 검사(끊은 덩어리를 이으면 원문과 같아야, 동사·지시어·연결어가 그 문장에 있어야). 정답지 표시는 `spec.mark`(주어 밑줄·동사 동그라미·수식어 괄호). 중등은 12/9 '너무 어렵다'고 해서 쉬운 판(data.v=2): STEP1 긴 문장 2개를 덩어리로 미리 잘라 두고 동사 동그라미·주어 밑줄은 학생이 직접(원장님 12/9) + 뜻 쓰기 → STEP2 주제문 번호·연결어 역할·지시어 가리키는 말 '고르기' → STEP3 지문 도식화(data.map: nodes{tag 통념·주장·이유·예시·결론…, text, key, n} + links 화살표 이름, 학생용은 첫 칸만 주고 나머지 다 비워 보기에서 고르기(원장님 12/9), 빈 칸은 높이 15mm 쓰기 줄, 제목·보기·상자는 `.dgm` 으로 한 쪽에 같이(12/10); 옛 v2 자료는 summary 한 줄 요약) → STEP4 문법 1~2개 쉬운 설명 + [A / B] 고르기. v 없는 옛 중등 자료는 옛 틀로. 도식화는 세 단계 모두(원장님 12/9 '초등·중등·고등 단계별로'): `clean_map` 공용, 초등 '③ 그림으로 정리하기'(누가·언제·무엇을·왜, 3~4칸), 중등 STEP3(4~6칸), 고등 '지문 도식화'(통념·주장·근거·예시·결론, 5~7칸). 보기는 가나다순. 결과 화면 '전체 지문 새로 만들기'(/reading/{id}/regenerate_all, 12/10)·'PDF만 다시 만들기'(/reading/{id}/render → reading_render, 12/22). 워드뱅크·보기 낱말은 동그라미 테두리 없이 ' / ' 로 구분(원장님 12/22, reading `.wb`·`.opt`, writing `.ang`·`.pick` — 새 PDF 에도 낱말 둘레 테두리 넣지 말 것). 고등 서술형 변환(12/10 '문제 의미를 모르겠다'): rewrite{target 밑줄 부분, ask 할 일, conds 〈조건〉 2~3개, answer} — 조건·할 일에 원문에 없는 정답 4단어 이상이 보이면 버림, 학생지는 target 밑줄(`spec.underline`). 중등 STEP4 문법(12/16 '답을 그대로 알려 준다'): 학생지는 '쉽게 말하면'·문법 이름 대신 지문 어구를 [정답 / 오답] 으로 고르기(pick·pick_answer, 고른 걸 넣으면 where 와 같아야) + 답 없는 힌트(hint, 정답 낱말 들어가면 버림) + 이유 한 줄 + 연습 2개(qs, 2번은 함정), 설명·이름은 정답지에만. 옛 자료는 힌트 자리에 문법 이름. 고등 워드뱅크(12/22): 요약문 (A)(B) 아래 Word Bank(summary_q.bank, 정답 2 + 함정, `word_bank` abc순, 함정 없으면 뺌, 정답지는 정답 주황) + 한 문장 요약 칸에 '쓸 수 있는 말'(summary_words 6~8개). 고등 주제문 해석(12/18): topic.tr(주제문 우리말 해석) — 학생지는 주제문 번호 아래 '주제문 해석' 쓰기 2줄, 정답지는 tr(없는 옛 자료는 topic.ko). 고등 논리 단서(12/17 '애매하다'): clues 에 to(이어지는 문장 번호, n 과 달라야)·target(지시어·대명사·a→the 가 가리키는 말, to 문장에 그대로 있어야)·role(연결어 관계 CLUE_ROLES) — 안 맞으면 버림, 학생지는 ( )번 + 가리키는 말 쓰기 / 관계에 ○, 정답지에 link 설명. 옛 자료(to 없음)는 옛 표. 고등 패러프레이즈 표(12/16 '요약문에 없는 표현', 12/17 '빈칸까지 찾으라니 어렵다'): `good_para` 가 학생이 보는 요약문(빈칸 뺀 부분)에 그대로 있고 빈칸 정답과 안 겹치고 지문 표현과 60% 이상 같지 않은 짝만 남김(저장·PDF 둘 다), 학생지는 보기(dst + 함정 para_decoy, `para_bank` abc순 ⓐⓑⓒ)에서 기호 고르기, 2짝 미만이면 표 뺌.
- **맞춤 대비 플랜** (원장님 요청 12/22, `app/coach/__init__.py`, `routes/coach.py` /coach, `handlers/coach.py` `coach_build`/`coach_plan`/`coach_render`, 표 `coach_plans`, PDF `pdf/coach.html`(분석·플랜)·`pdf/coach_parent.html`(학부모 한 장)·`_coach_style.html`, 메뉴 '시험 운영'): 채점된 시험지 사진(컬러 그대로 — 빨간 펜, 최대 8쪽) → Gemini(READ_SYSTEM '채점된 영어 시험지를 읽는', devfake 있음)가 문항마다 유형·O/X·학생 답·정답·묻는 것 → `stats`(유형별 정답률·잃은 점수, 코드) → Gemini(PLAN_SYSTEM '맞춤 대비 코치', 음슴체)가 총평·약한 유형 원인/처방·주차별 플랜(weeks 1~8)·맞춤 문제 구성(mix, VARIANT_MAP 유형만, 합 40 이하)·학부모 글. 결과 화면에서 잘못 읽은 O/X·유형 고쳐 '이대로 다시 분석'(coach_plan). 맞춤 문제는 AI가 알아서 만들지 않음(원장님 12/22): 결과 화면 '맞춤 문제 구성 · 만들기'에서 선생님이 유형별 문항 수를 고치고 '+ 유형 추가'로 아무 유형이나 넣고(options.counts, `routes/coach._mix_rows`), 시험에 나온 유형(📌, `exam_types`)은 빠짐없이 최소 `MIN_PER_TYPE`=2문항(`ensure_exam_min` — 플랜 저장·화면·만들기 때 모두, 합 40 넘으면 큰 것부터 줄임) 시험 지문 + 목표 어법(공통 common_grammar / 지문별 p_grammar, `merge_grammar`)을 넣고 버튼을 눌러야 `make_variant_set` → VariantSet(options.coach_id) → variant_build. 어법 유형이 있는데 목표 어법이 비면 막음. 학생 시험 결과 화면에 '📋 채점 시험지로 맞춤 대비 플랜' 링크(/coach/new?student=id).
- **에세이 첨삭** (`app/essay/__init__.py`, `routes/essay.py` /essay, `handlers/essay.py` `essay_build`/`essay_render`, 표 `essays`, PDF `pdf/essay.html`, 화면·PDF 공용 `essay/_report.html`·`_report_css.html`): 원장님 요청(12/14, 인스타 'Worksheet Studio 에세이 피드백' 참고). 손글씨 사진(최대 4장·PDF) 또는 붙여 넣은 글 + 학년(초3~고3)·설명 언어(한국어/English/둘 다) → Gemini 받아쓰기(OCR_SYSTEM, 틀린 것도 그대로) → 첨삭(SYSTEM '에세이 첨삭 선생님', devfake 있음): 총평·잘한 점·보완할 점·생각 넓히기 질문·Teacher's Markup(orig 가 받아쓴 글에 그대로 있어야 남김, `clean`)·루브릭 6기준×4단계·2차 수정 체크리스트 + 다시 써 보기 줄 쪽. 리포트 구성 체크(options.sections)는 결과 화면에서 바꾸면 PDF만 다시. 받아쓴 글 고쳐서 '이 글로 첨삭 다시', '사진에서 다시 받아쓰기'. 사진은 StoredFile(JPEG, 회색조)로 DB에만.
- **라이팅 구조 → 숙제 → 첨삭** (원장님 요청 12/14, 시퀀스: 지문 → 구조 → 학생이 쓰기 → 첨삭 → 선생님 확인 후 공개): `app/writing/__init__.py`(SYSTEM '라이팅 구조 설계 선생님', devfake 있음, 학년별 자동 elem 3칸 문장 틀 / mid 4문단 / high 5문단+반론), `routes/writing.py` /writing, `handlers/writing.py` `writing_build`/`writing_render`, 표 `writing_sets`, PDF `pdf/writing.html`(학생 워크시트 STEP1 지문·쓰기 질문 → STEP2 생각 꺼내기(원장님 12/17 '브레인스토밍이 약하다' → ① 생각 열기 질문 think_qs ② 나의 선택+확신도 ③ 이유 나무: 이유→왜·예→그래서, REASONS 초2·중2·고3칸, angles 관점 칩, 고등은 근거 종류 체크, ★ 가장 힘센 이유 ④ 반대쪽 한 마디 counter(중·고) + 지문 내용·'막힐 때만 보는' 아이디어 뱅크·단어; 정답지엔 plan_ex 예시. 온라인 숙제도 같은 질문 + 이유 나무 메모 칸 → Essay options.plan, 첨삭 화면에서 선생님이 봄) → STEP3 문단별 문장 틀+쓰기 줄 → STEP4 점검, key=True 면 예시 글). 숙제 할 일 kind `writing`(`homework/spec.py` `task_writing` 이 구조를 복사), 학생 화면 `routes/student_writing.py` + `student/hw_writing.html`(칸마다 타이핑, 문장 틀·연결어 누르면 들어감, 또는 종이 사진) → Essay(student_id·homework_id 컬럼, options writing_id·task·draft·released·guide) + `essay_build`(guide 로 구조대로 썼는지도 봄). 선생님: 숙제 표 칸 → 첨삭 화면 '첨삭 고치기'(/essay/{id}/edit) → '확인했어요 · 학생에게 보내기'(/essay/{id}/release, 푸시 알림, 다음 확인할 글로). 에세이 목록 '숙제 · 확인 필요' 탭. 학생은 첨삭을 보고 2차·3차 글(MAX_DRAFTS 3, 이전 글이 칸에 들어감). 종이로 쓴 글은 /essay/new?writing=id 로 올려 같은 구조 기준 첨삭.
- **에세이 여러 명 한꺼번에** (원장님 12/14 '한 명씩은 너무 빡세다'): /essay/batch (`essay/batch_new.html`) — 반 고르고 사진 여러 장(브라우저에서 1800px JPEG로 줄여 fetch), 사진마다 학생 고르기(안 고르면 OCR 이 종이 이름 칸을 읽어 student_name, OCR_SYSTEM name), '앞 장과 같은 학생'으로 2쪽 묶기, 라이팅 구조 연결. Essay 마다 options.batch(토큰)·batch_title·batch_no, 작업은 한 명씩 essay_build. /essay/batch/{token} 진행 표 + '전체 PDF 하나로'(작업 `essay_batch_pdf`, `pdf._merge`, 첫 글 options.batch_file_id), 첨삭 화면 '← 앞 학생 / 다음 학생 →'. 최대 60명.
- **10단계 본문 워크북**: 유형별/지문별 순서 선택, 지문마다 새 쪽. 5단계는 '이야기 순서배열'(옛 동사형 자리, 키 s5 그대로, `spec.story_order` 로 코드가 만듦). PDF는 사이트 톤(남색 #1B2A5C, Jua 제목).
- **목록에서 골라 지우기·전체 삭제** (원장님 12/24, app.js 맨 끝 `FEATS`): 자료 목록 화면(/analysis·/variant 등 18개, 숙제·시험 결과는 뺌)의 `table.list` 칸마다 체크 + '🗑 선택 삭제'·'전체 삭제(n개)'. 고른 것마다 원래 있던 `/<기능>/{id}/delete` 를 `X-Bulk: 1` 로 차례로 부르고(이때 `web.flash` 는 안 쌓음), 목록 주소로 돌아오면 성공, 아니면(만드는 중 등) 못 지운 것으로 알려 줌. 새 기능 목록도 표 + `/<기능>/{id}` 링크 + `/{id}/delete` 면 FEATS 에 이름만 넣으면 됨.
- **지문 나누기·합치기** (app.js 맨 끝): 지문 카드 화면 어디서나 textarea 아래 '단락별로 나누기'(빈 줄, 없으면 줄바꿈)·'커서 위치에서 나누기'·'아래 지문과 합치기'. 카드 내용을 목록으로 모아 고친 뒤 #add-passage / [data-remove] 로 카드 수를 맞춤.
- **문장 시험지**: 원장님 요청(11/26)으로 메뉴에서 뺌 (라우트·옛 자료는 남겨 둠).
- **학습관리** (`routes/care.py`, `routes/parent.py`, `app/care.py`, `app/push.py`): 리포트닷(reportdot.net)을 참고한 매일 기록 표 + 학부모 PWA. 표: `care_class_days`(반 하루), `care_records`(학생 하루, 반 값보다 우선), `care_notices`, `parent_push_subs`(학부모 폰, 학생 숙제 알림 `push_subs`와 따로), `push_logs`, VAPID 키는 숙제 알림과 같은 `app_secrets`. 학부모 링크 `/p/{students.parent_token}`, 서비스워커 `/p/sw.js`(static/parent-sw.js). 알림은 스레드로 바로 보냄(작업 대기열 아님). 2단계(`routes/care_more.py`): 교재 `care_books`·`care_book_uses`(목차 units, 반/학생 연결, 교재 화면 맨 아래 보관함으로 옮기기·교재 지우기, 구분 `care_books.category` phonics/reading/grammar/writing/''(기타) → 교재 목록 탭 ?cat=, 매일 기록 진도 고르기 창도 구분 탭 → 교재), 매일 기록 진도 `prog_items`, 사진 `care_photos`·`care_photo_students`(DB에 JPEG, QR 업로드 `care_upload_tokens` /up/), 학부모 알림 보내는 방법 반마다 `class_groups.care_opts`(매일 / 주 1회 모아서: dow·hour, 매일 기록 화면 아래 '📮', `care.weekly_catch_up` 이 push 루프 5분마다 — 그 주 7일 기록을 학생마다 알림 하나로, 원장님 요청 12/7), 월간 리포트 `care_reports`(숫자는 `care.report_data` 로 매번 계산, 학부모 /p/{token}/r/{id}). AI: 목차 사진 → 단원(TOC_SYSTEM), 리포트 코멘트 초안(REPORT_SYSTEM), devfake 에 가짜 답 있음. 학생 온라인 숙제 완료 알림(원장님 12/15): `student._record`/`_record_retry` 에서 done 이 처음 켜질 때 `_tell_parent` 가 그날 care_records.hw 를 O(비었거나 X 일 때만) + 학부모 앱에 바로 '○○ 숙제 완료 ✓'(kind homework, `care.hw_result_line`), 학부모 화면 '온라인 숙제 · 단어 시험'(`care.homework_for_parent`, #hw — 아직 안 한 숙제(마감 1주 안)도 '아직'으로 위에). 마감 전날 안 한 학생 알림만 학부모 앱에도 같이(원장님 12/17 '마감 전에만', `push._tell_parents`, kind hw_remind, `homework_remind` 안에서 — 새 숙제 알림은 학생에게만). 형제 묶기(원장님 12/14): `students.family` 같은 값끼리 형제 — 학부모 앱 연결 탭에서 묶기/풀기(학부모 번호 같으면 '형제인가요?' 제안), 학부모 화면 위 아이 이름 탭(`care.siblings`), 앱 이름 '학원 첫째·둘째', 한 아이에서 알림 켜면 `care.share_subs` 가 형제 모두에 연결, `push.deliver` 는 같은 폰에 같은 제목·내용이면 한 번만. 아직 없는 것: 선생님별 담당 반 권한, 주간·일간 리포트 따로(기간은 자유롭게 고를 수 있음). 사진이 많아지면 Neon 무료 용량(0.5GB)을 봐야 함.
- **문법뱅크** (`app/bank`):
  - 분류는 지인에듀(ginedu.com/grammar_bank) 체계: 학년 단계 7개(g1 초등기초 ~ g7 고등) → 중분류 91 → 소분류 707, `bank/taxonomy.txt`.
  - 문항 `cat` = "학년 단계 · 중분류", `subcat` = 소분류, `tier`, `sub_id`. 원래 분류는 `old_cat`/`old_sub`.
  - 재배치 규칙: `bank/rules.py` (교재 학년 단계 + 기존 분류, 동점이면 높은 단계).
  - 문제 만들기 화면 `/bank/build`: 지인에듀 배치(학년 단계 탭 → 중분류 트리 → 소분류 체크, 개념·분량·문항 조건·세트 수, PDF 출력 설정 탭).
  - 개념 설명 카드: Gemini로 소분류마다 만들어 `bank_concepts` 테이블에 저장, PDF 앞에 들어감.
  - **AI 문항 채우기** (`handlers/bank.py` `bank_fill`, 가져오기 화면 버튼): 빈 중분류(중분류당 200) / 빈 소분류(소분류당 N) / 멈춘 작업 이어받기(resume). 문제 만든 뒤 AI가 다시 풀어 보고 안 맞으면 버림. 가져오기 화면 아래 'AI 문항 채우기 작업' 표에 최근 작업 상태·채운 수가 나오고, 덜 찬 작업엔 '이어서 채우기' 버튼(같은 작업이 돌고 있으면 막힘). `book="AI 생성 문항"`, `src="AI 생성"`, 밑줄은 〔 〕.

## 남은 일
- **원장님 요청(11/18): 문법뱅크 그만 만들기.** AI 문항 채우기는 `handlers/bank.py` `FILL_PAUSED = True` 로 꺼 둠(버튼 숨김, 대기·재시작 작업도 바로 끝남). 이미 만든 문항·문제 만들기 화면은 그대로. 아래 문법뱅크 항목들은 원장님이 다시 하자고 할 때까지 보류.
- **원장님 요청(11/13 밤): 모든 소분류를 100문항씩.** 가져오기 화면 '소분류마다 문항 수 맞추기'(min_total=100) — 교재 문항 + AI 문항이 100이 되도록 모자란 만큼만 AI로 만듦. 배포 후, 다른 채우기 작업이 끝난 다음에 누를 것 (수만 문항, 여러 시간).
- 2026-11-13 시작한 채우기 작업(작업 69: 빈 소분류 20씩, 작업 70: 68번 이어서) 결과 확인 — 가져오기 화면의 작업 표에서 '이어서 채우기'.
- 남은 빈 소분류 확인 (`/bank/build` 에서 0인 소분류).
- 문법뱅크 정답 점검 (원장님이 분류 재배치 뒤로 미룸) — 학년 단계별로.
- AI 생성 문항 검수.

## "mirae" 목소리

"mirae"는 이 저장소 주인(미래쌤)의 복제 목소리 이름이다. 사용자가 "mirae 목소리로"라고 하거나,
영상·음성·내레이션을 만들어 달라고 하면서 목소리를 따로 지정하지 않으면 **mirae 목소리**를 쓴다.

- 엔진: Chatterbox 다국어(MIT 라이선스, 상업적 이용 가능), CPU에서 실행. 한국어·영어 모두 지원.
- 코드: `tools/voice/setup.sh`(설치), `tools/voice/speak.py`(원고 → mp3/wav).
- **기준 녹음은 저장소에 없다**(공개 저장소라서 일부러 넣지 않음). 커밋하지 말 것.
  다음 순서로 구한다.
  1. 이번 세션에서 사용자가 첨부한 녹음 파일
  2. 사용자 Google Drive의 `mirae_voice_ref.mp3`(파일 ID `1_a91ayM8qblb3Xo6pQ3NmqNELNnkVGy9`, 비공개).
     Google Drive 커넥터의 `download_file_content`로 받으면 mp3가 tool-results 폴더에 저장되고
     그 경로가 결과에 나온다. 그 경로를 `--ref`로 쓴다. ID로 안 되면 제목으로 검색한다.
  3. 둘 다 없으면 사용자에게 녹음 파일 첨부를 요청
- Higgsfield 목소리 복제는 크레딧 부족으로 쓰지 않는다. 사용자가 따로 요청할 때만 쓴다.

### 실행 방법

```bash
bash tools/voice/setup.sh "$VENV"            # 처음 한 번, 2~3분
HF_HUB_DISABLE_XET=1 "$VENV/bin/python" tools/voice/speak.py \
  --ref <기준녹음> --file script.txt --out narration.mp3
```

- `HF_HUB_DISABLE_XET=1` 이 필요하다(이 환경에서는 Hugging Face Xet 서버가 막혀 있음).
- 원고는 문장 단위로 생성된다. 줄 앞에 `[ko]`/`[en]`을 붙이면 언어를 지정하고, 없으면 한글 유무로 자동 판별한다.
- `$VENV`는 스크래치패드 같은 임시 위치를 쓴다. 저장소 안에 만들지 않는다.
- 문장 하나에 CPU로 15~40초 걸린다. 긴 원고는 백그라운드로 돌린다.

### 영상 만들기

1. 위 방법으로 mirae 목소리 내레이션(mp3)을 만든다.
2. 영상(사용자가 준 영상, 이미지 슬라이드, 또는 생성한 영상)에 ffmpeg으로 내레이션을 입힌다.
   예: `ffmpeg -i video.mp4 -i narration.mp3 -map 0:v -map 1:a -c:v copy -shortest out.mp4`
   이미지 슬라이드라면 내레이션 길이에 맞춰 이미지를 이어 붙인다.
3. 결과물은 사용자에게 파일로 보낸다.
