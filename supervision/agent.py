"""P7 agent: monitor agent heartbeats/status and expose Prometheus metrics."""

import logging
import os
import threading
import time
from datetime import datetime

from prometheus_client import Counter, Gauge, Histogram, start_http_server

try:
    from Agent_skeleton.base_agent import BaseAgent
except ImportError:  # Docker image copies the shared base module at its root.
    from base_agent import BaseAgent


HEARTBEAT_INTERVAL = float(os.getenv("HEARTBEAT_INTERVAL", "5"))
FAILURE_AFTER = 3 * HEARTBEAT_INTERVAL

AGENT_ONLINE = Gauge(
    "gl3_agent_online", "1 if an agent is considered online", ["agent"]
)
LAST_HEARTBEAT = Gauge(
    "gl3_agent_last_heartbeat_timestamp_seconds",
    "Unix timestamp of the last heartbeat received from an agent",
    ["agent"],
)
MISSED_HEARTBEATS = Gauge(
    "gl3_agent_missed_heartbeats", "Estimated consecutive missed heartbeats", ["agent"]
)
TECHNICAL_ALERTS = Counter(
    "gl3_technical_alerts_total", "Technical alerts emitted by supervision", ["agent"]
)
SECURITY_ALERTS = Counter(
    "gl3_security_alerts_total", "Security alerts observed by supervision", ["level"]
)
VERIFICATION_LATENCY = Histogram(
    "gl3_verification_latency_seconds",
    "Elapsed time from fall detection to verification decision",
    buckets=(0.5, 1, 2, 3, 5, 7, 10, 15, 30),
)
NOTIFICATION_LATENCY = Histogram(
    "gl3_notification_latency_seconds",
    "Elapsed time from verification decision to caregiver notification display",
    buckets=(0.5, 1, 2, 3, 5, 7, 10, 15, 30),
)
ISOLATION_RESULTS = Counter(
    "gl3_isolation_results_total",
    "Isolation execution outcomes reported by P4",
    ["action", "result"],
)


class SupervisionAgent(BaseAgent):
    def __init__(self):
        super().__init__(name="supervision")
        self._lock = threading.Lock()
        self._last_seen = {}
        self._reported_down = set()
        self._status = {}

    def setup(self):
        metrics_port = int(os.getenv("METRICS_PORT", "8000"))
        start_http_server(metrics_port, addr="0.0.0.0")
        self.subscribe("agents/+/heartbeat", self._on_heartbeat, qos=0)
        self.subscribe("agents/+/status", self._on_status, qos=1)
        self.subscribe("site/+/decision", self._on_decision, qos=1)
        self.subscribe("site/+/notification", self._on_notification, qos=1)
        self.subscribe("agents/isolement/resultat", self._on_isolation_result, qos=1)
        self.subscribe("securite/alerte", self._on_security_alert, qos=1)
        self.log.info("Prometheus metrics available on port %s", metrics_port)

    def _agent_from_topic(self, topic, suffix):
        parts = topic.split("/")
        if len(parts) == 3 and parts[0] == "agents" and parts[2] == suffix:
            return parts[1]
        return None

    def _mark_seen(self, agent, when=None):
        now_mono = time.monotonic()
        with self._lock:
            self._last_seen[agent] = now_mono
            self._status[agent] = "en_ligne"
            self._reported_down.discard(agent)
        if when is None:
            when = time.time()
        LAST_HEARTBEAT.labels(agent).set(when)
        MISSED_HEARTBEATS.labels(agent).set(0)
        AGENT_ONLINE.labels(agent).set(1)

    def _on_heartbeat(self, topic, data):
        agent = self._agent_from_topic(topic, "heartbeat")
        if not agent or data.get("source") != agent:
            self.log.warning("Heartbeat/topic mismatch on %s", topic)
            return
        self._mark_seen(agent)

    def _on_status(self, topic, data):
        agent = self._agent_from_topic(topic, "status")
        if not agent or data.get("source") != agent:
            self.log.warning("Status/topic mismatch on %s", topic)
            return
        state = data.get("etat")
        if state == "en_ligne":
            self._mark_seen(agent)
        elif state == "hors_ligne":
            with self._lock:
                self._status[agent] = "hors_ligne"
            AGENT_ONLINE.labels(agent).set(0)
            self._publish_agent_down(agent, "Last Will ou arrêt propre reçu")

    def _on_decision(self, topic, data):
        detected = data.get("t_detection")
        decided = data.get("horodatage")
        if not detected or not decided:
            return
        try:
            start = datetime.fromisoformat(detected.replace("Z", "+00:00"))
            end = datetime.fromisoformat(decided.replace("Z", "+00:00"))
            elapsed = (end - start).total_seconds()
            if elapsed >= 0:
                VERIFICATION_LATENCY.observe(elapsed)
        except (TypeError, ValueError):
            self.log.warning("Invalid decision timestamps on %s", topic)

    def _on_security_alert(self, _topic, data):
        level = data.get("niveau")
        if level in ("alerte", "isolement"):
            SECURITY_ALERTS.labels(level).inc()

    def _on_notification(self, topic, data):
        parts = topic.split("/")
        if len(parts) != 3 or parts[0] != "site" or parts[2] != "notification":
            return
        try:
            decided = datetime.fromisoformat(data["t_decision"].replace("Z", "+00:00"))
            notified = datetime.fromisoformat(data["t_notification"].replace("Z", "+00:00"))
            elapsed = (notified - decided).total_seconds()
            if elapsed >= 0:
                NOTIFICATION_LATENCY.observe(elapsed)
        except (KeyError, TypeError, ValueError):
            self.log.warning("Invalid notification timestamps on %s", topic)

    def _on_isolation_result(self, topic, data):
        if topic != "agents/isolement/resultat" or data.get("source") != "isolement":
            self.log.warning("Isolation result/topic mismatch on %s", topic)
            return
        action = data.get("action")
        result = data.get("resultat")
        if action not in ("isoler", "lever") or result not in ("ok", "refuse", "erreur"):
            self.log.warning("Invalid isolation result on %s", topic)
            return
        if not data.get("ref_id"):
            self.log.warning("Isolation result without ref_id on %s", topic)
            return
        ISOLATION_RESULTS.labels(action, result).inc()

    def _publish_agent_down(self, agent, detail):
        with self._lock:
            if agent in self._reported_down:
                return
            self._reported_down.add(agent)
        self.publish(
            "supervision/alerte_technique",
            {
                "agent_en_panne": agent,
                "gravite": "critique",
                "detail": detail,
            },
            qos=1,
        )
        TECHNICAL_ALERTS.labels(agent).inc()

    def loop(self):
        while self.running:
            now = time.monotonic()
            with self._lock:
                snapshots = list(self._last_seen.items())
            for agent, last_seen in snapshots:
                elapsed = now - last_seen
                missed = max(0, int(elapsed // HEARTBEAT_INTERVAL))
                MISSED_HEARTBEATS.labels(agent).set(missed)
                if elapsed >= FAILURE_AFTER:
                    AGENT_ONLINE.labels(agent).set(0)
                    self._publish_agent_down(agent, "3 heartbeats manqués")
            self._stop.wait(1)


if __name__ == "__main__":
    SupervisionAgent().run()
