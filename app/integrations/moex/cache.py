from collections import OrderedDict
from collections.abc import Hashable
from threading import Lock
from time import monotonic


class TTLCache[K: Hashable, V]:
    def __init__(self, ttl: float, max_size: int):
        self.ttl = ttl
        self.max_size = max_size
        self.entries: OrderedDict[K, tuple[float, V]] = OrderedDict()
        self.lock = Lock()

    def get(self, key: K) -> V | None:
        with self.lock:
            entry = self.entries.get(key)
            if entry is None:
                return None
            expires_at, value = entry
            if expires_at <= monotonic():
                del self.entries[key]
                return None
            return value

    def put(self, key: K, value: V) -> None:
        with self.lock:
            self.entries[key] = (monotonic() + self.ttl, value)
            self.entries.move_to_end(key)
            if len(self.entries) > self.max_size:
                self.entries.popitem(last=False)
