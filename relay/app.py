"""미래샘 Gemini 중계 서버 (Render 오리건, 무료).

사이트 서버(싱가포르)가 Google 에게 '지원 안 되는 지역'으로 막힐 때, 사이트가 이 서버를 거쳐 Gemini 를 부름.
- Google Gemini API(generativelanguage.googleapis.com) 로만 보냄. 다른 곳으로는 못 보냄.
- API 키는 사이트가 보낸 x-goog-api-key 를 그대로 넘기기만 하고 저장하지 않음.
"""
import httpx
from fastapi import FastAPI, Request, Response

GOOGLE = "https://generativelanguage.googleapis.com"
app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
client = httpx.AsyncClient(timeout=300)


@app.get("/healthz")
async def healthz():
    return {"ok": True}


@app.api_route("/v1beta/{path:path}", methods=["GET", "POST"])
async def forward(path: str, request: Request):
    key = request.headers.get("x-goog-api-key", "")
    if not key:
        return Response('{"error":{"message":"no key"}}', status_code=401, media_type="application/json")
    r = await client.request(request.method, f"{GOOGLE}/v1beta/{path}", params=request.query_params,
                             content=await request.body(),
                             headers={"x-goog-api-key": key, "content-type": request.headers.get("content-type", "application/json")})
    return Response(r.content, status_code=r.status_code, media_type=r.headers.get("content-type", "application/json"))
