"""Numbers about this backend instance, in the format of Prometheus. See /metrics.

Labels never name customers: that would reveal them, and create a series for each.
"""

from prometheus_client import CollectorRegistry, Counter, Gauge, Histogram, ProcessCollector


class Metrics:
    def __init__(self) -> None:
        # Not the library's global registry, because tests create several applications.
        self.registry = registry = CollectorRegistry()
        ProcessCollector(registry=registry)

        self.requests = Counter(
            "configmesh_http_requests",
            "Answered requests",
            ["method", "route", "status"],
            registry=registry,
        )
        self.request_seconds = Histogram(
            "configmesh_http_request_duration_seconds",
            "Time until the answer starts",
            ["method", "route"],
            buckets=(0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10),
            registry=registry,
        )
        self.sdk_connections = Gauge(
            "configmesh_sdk_connections", "SDKs connected to this instance", registry=registry
        )
        self.sdk_connections_opened = Counter(
            "configmesh_sdk_connections_opened",
            "Connections opened by SDKs. Grows quickly if they cannot stay connected",
            registry=registry,
        )
        self.events_published = Counter(
            "configmesh_events_published", "Events sent to Redis", registry=registry
        )
        self.events_received = Counter(
            "configmesh_events_received", "Events received from Redis", registry=registry
        )
        self.event_delay_seconds = Histogram(
            "configmesh_event_delay_seconds",
            "Time from a change until this instance received its event",
            buckets=(0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10, 30, 60, 300),
            registry=registry,
        )
        self.outbox_pending = Gauge(
            "configmesh_outbox_pending_events", "Events waiting in PostgreSQL", registry=registry
        )
        self.outbox_oldest_seconds = Gauge(
            "configmesh_outbox_oldest_event_seconds",
            "How long the oldest waiting event has been waiting",
            registry=registry,
        )
        self.background_failures = Counter(
            "configmesh_background_failures",
            "Failed attempts of the background work",
            ["step"],
            registry=registry,
        )
