from contextlib import contextmanager
from math import ceil
from threading import Lock
from time import monotonic, sleep

from app.core.exceptions import ApiError


def remaining(deadline: float) -> float:
    seconds = deadline - monotonic()
    if seconds <= 0:
        raise ApiError(504)
    return seconds


class RateLimiter:
    def __init__(self, interval: float):
        self.interval = interval
        self.next_start = 0.0
        self.cooldown_until = 0.0
        self.failures = 0
        self.lock = Lock()

    @contextmanager
    def permit(self, deadline: float):
        if not self.lock.acquire(timeout=remaining(deadline)):
            raise ApiError(504)
        try:
            now = monotonic()
            if now < self.cooldown_until:
                raise ApiError(503, retry_after=ceil(self.cooldown_until - now))
            delay = self.next_start - now
            if delay > 0:
                if delay >= remaining(deadline):
                    raise ApiError(504, retry_after=ceil(delay))
                sleep(delay)
            remaining(deadline)
            self.next_start = monotonic() + self.interval
            yield
        finally:
            self.lock.release()

    # Called only while a permit is held.
    def record(self, *, temporary_failure: bool, cooldown: int | None) -> int | None:
        self.failures = self.failures + 1 if temporary_failure else 0
        if self.failures >= 3:
            cooldown = max(60, cooldown or 0)
            self.failures = 0
        if cooldown is not None:
            self.cooldown_until = monotonic() + cooldown
        return cooldown
