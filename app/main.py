import os
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.middleware.sessions import SessionMiddleware

from . import handlers  # noqa: F401  (작업 처리기 등록)
from .config import BASE_DIR, SECRET_KEY
from .db import init_db
from .jobs import start_workers, stop_workers
from .routes import coach, writing, analysis, bank, auth, briefing, care, care_more, comprehension, essay, exam, final, flow, grammar, home, homework, hwplan, leveltest, library, mock, ocr, paraphrase, parent, pwa, reading, reports, roster, sentence, settings, student, student_writing, summary, textbook, trend, variant, vocab
from .web import LoginRequired, NoPermission, render


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    from .leveltest.pack import seed_builtin_background
    seed_builtin_background()  # 사이트에 들어 있는 레벨테스트 시험지를 학원마다 넣기
    from .vocab.builtin import seed_background as seed_vocab
    seed_vocab()  # 사이트에 들어 있는 기본 단어장(수능 1200)을 학원마다 넣기
    start_workers()
    from . import push
    push.start()  # 마감 전날 숙제 알림
    yield
    push.stop()
    stop_workers()


app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None)
app.add_middleware(SessionMiddleware, secret_key=SECRET_KEY, session_cookie="hw_session", max_age=60 * 60 * 24 * 30, same_site="lax",
                   https_only=os.getenv("RENDER") == "true")  # Render(https)에서는 쿠키를 https 로만


@app.middleware("http")
async def student_code_guard(request, call_next):
    """학생 코드(/s/코드) 맞히기 막기: 한 곳(IP)에서 15분에 틀린 코드 20번이면 잠깐 잠금."""
    from starlette.responses import HTMLResponse
    from . import throttle
    path = request.url.path
    if not path.startswith("/s/"):
        return await call_next(request)
    key = [f"code-ip:{throttle.client_ip(request)}"]
    wait = throttle.locked(key, limit=20, window=15 * 60)
    if wait:
        return HTMLResponse(f"<meta charset='utf-8'><p style='font:16px sans-serif;padding:24px'>잘못된 코드를 너무 많이 넣어서 잠깐 막았어요. {wait}분 뒤에 다시 해 주세요.</p>", 429)
    resp = await call_next(request)
    if resp.status_code == 404:  # 없는 코드 (학생은 평소 404 를 볼 일이 거의 없음)
        throttle.fail(key)
    return resp
app.mount("/static", StaticFiles(directory=str(BASE_DIR / "static")), name="static")

for r in (auth, home, settings, roster, student, student_writing, briefing, care, care_more, parent, comprehension, analysis, summary, flow, textbook, vocab, grammar, variant, sentence, paraphrase, reports, hwplan, homework, exam, trend, mock, final, reading, essay, writing, coach, leveltest, library, bank, ocr, pwa):
    app.include_router(r.router)


@app.exception_handler(NoPermission)
async def no_permission(request: Request, exc: NoPermission):
    from .features import BY_KEY
    f = BY_KEY.get(str(exc.args[0]) if exc.args else "")
    return render(request, "no_permission.html", {"feature": f}, 403)


@app.exception_handler(LoginRequired)
async def to_login(request: Request, exc: LoginRequired):
    return RedirectResponse("/login", status_code=303)


@app.exception_handler(StarletteHTTPException)
async def http_error(request: Request, exc: StarletteHTTPException):
    if request.url.path.startswith("/api/"):
        from fastapi.responses import JSONResponse

        return JSONResponse({"detail": exc.detail}, status_code=exc.status_code)
    message = exc.detail if isinstance(exc.detail, str) and exc.status_code != 404 else "페이지를 찾을 수 없습니다."
    return render(request, "error.html", {"message": message, "code": exc.status_code}, exc.status_code)


@app.get("/healthz")
def healthz():
    return {"ok": True}
