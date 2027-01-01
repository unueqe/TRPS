from collections import deque
from math import ceil
from time import monotonic

from fastapi import HTTPException, Request


class LoginLimiter:
    """Sliding window for a single application event loop."""

    def __init__(self) -> None:
        self.attempts: dict[str, deque[float]] = {}
        self.pending: deque[tuple[float, str]] = deque()

    def check(self, source: str, now: float) -> None:
        while self.pending and self.pending[0][0] <= now - 60:
            _, host = self.pending.popleft()
            queue = self.attempts[host]
            queue.popleft()
            if not queue:
                del self.attempts[host]
        attempts = self.attempts.setdefault(source, deque())
        if len(attempts) >= 5:
            delay = max(1, ceil(attempts[0] + 60 - now))
            raise HTTPException(429, headers={"Retry-After": str(delay)})
        attempts.append(now)
        self.pending.append((now, source))


async def limit_login(request: Request) -> None:
    request.app.state.login_limiter.check(
        request.client.host if request.client else "unknown", monotonic()
    )
