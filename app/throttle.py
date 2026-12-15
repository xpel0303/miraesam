"""로그인·학생 코드 맞히기 막기: 일정 시간 안에 너무 많이 틀리면 잠깐 잠금 (서버 메모리, 서버가 다시 켜지면 초기화)."""
import threading
import time

from fastapi import Request

_lock = threading.Lock()
_fails: dict[str, list[float]] = {}


def client_ip(request: Request) -> str:
    fwd = request.headers.get("x-forwarded-for", "")  # Render 는 앞단 프록시가 진짜 주소를 여기에 넣음
    if fwd:
        return fwd.split(",")[0].strip()
    return request.client.host if request.client else "?"


def _recent(key: str, window: float) -> list[float]:
    now = time.time()
    xs = [t for t in _fails.get(key, []) if now - t < window]
    if xs:
        _fails[key] = xs
    else:
        _fails.pop(key, None)
    return xs


def locked(keys: list[str], limit: int, window: float) -> int:
    """잠겨 있으면 풀릴 때까지 남은 분(1 이상), 아니면 0."""
    with _lock:
        for k in keys:
            xs = _recent(k, window)
            if len(xs) >= limit:
                return max(1, int((xs[0] + window - time.time()) // 60) + 1)
    return 0


def fail(keys: list[str]) -> None:
    with _lock:
        now = time.time()
        for k in keys:
            _fails.setdefault(k, []).append(now)
        if len(_fails) > 20000:  # 메모리 보호
            for k in list(_fails)[:10000]:
                _fails.pop(k, None)


def clear(keys: list[str]) -> None:
    with _lock:
        for k in keys:
            _fails.pop(k, None)
