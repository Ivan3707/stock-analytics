import logging

from prometheus_client import CollectorRegistry, Counter, Gauge, Histogram

from app.core.logging import event

BUCKETS = (0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 0.75, 1, 1.5, 2.5, 5, 10, 30, 60)


class Metrics:
    """One registry per FastAPI application, shared by its worker threads."""

    def __init__(self):
        registry = self.registry = CollectorRegistry()
        self.requests = Counter(
            "http_requests_total",
            "Completed requests",
            ("method", "route", "status"),
            registry=registry,
        )
        self.duration = Histogram(
            "http_request_duration_seconds",
            "Time until response headers",
            ("method", "route"),
            buckets=BUCKETS,
            registry=registry,
        )
        self.active = Gauge("http_requests_in_progress", "Active user requests", registry=registry)
        self.moex = Counter(
            "moex_requests_total", "HTTP attempts", ("operation", "result"), registry=registry
        )
        self.moex_duration = Histogram(
            "moex_request_duration_seconds",
            "HTTP attempt duration",
            ("operation",),
            buckets=BUCKETS,
            registry=registry,
        )
        self.retries = Counter(
            "moex_retries_total", "Additional HTTP attempts", ("operation",), registry=registry
        )
        self.hits = Counter("moex_cache_hits_total", "Cache hits", ("cache",), registry=registry)
        self.misses = Counter(
            "moex_cache_misses_total", "Cache misses", ("cache",), registry=registry
        )
        self.sync = Counter("sync_operations_total", "Sync results", ("result",), registry=registry)
        self.candles = Counter(
            "candles_upserted_total", "Committed inserts and updates", registry=registry
        )
        self.analytics = Histogram(
            "analytics_duration_seconds",
            "Analytics service duration",
            ("operation",),
            buckets=BUCKETS,
            registry=registry,
        )
        self.database = Gauge("database_up", "Last health probe result", registry=registry)
        self.database.set(float("nan"))

    def cache(self, name: str, hit: bool) -> None:
        (self.hits if hit else self.misses).labels(name).inc()
        if hit:
            event("cache_hit", logging.DEBUG, cache=name)
