"""Tests unitaires P6 sans broker ni Containerlab."""

import json
import importlib.util
import logging
import os
import sys
import tempfile
import threading
import types
import unittest
from http.server import ThreadingHTTPServer
from unittest.mock import Mock, patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

if importlib.util.find_spec("paho") is None:
    base_agent = types.ModuleType("base_agent")

    class BaseAgent:
        def __init__(self, name=None):
            self.name = name
            self.client = Mock()
            self.log = logging.getLogger(name)

        def subscribe(self, *_args, **_kwargs):
            pass

        def publish(self, *_args, **_kwargs):
            pass

    base_agent.BaseAgent = BaseAgent
    from datetime import datetime, timezone

    base_agent.now_iso = lambda: datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    sys.modules["base_agent"] = base_agent

from comm.agent import CommunicationAgent


class TestCommunicationAgent(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.env = patch.dict(
            os.environ,
            {"COMM_DB_PATH": os.path.join(self.temp_dir.name, "comm.sqlite"), "LOG_LEVEL": "WARNING"},
        )
        self.env.start()
        self.agent = CommunicationAgent()
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), self.agent._handler_type())
        self.server.agent = self.agent
        self.server_thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.server_thread.start()
        self.base_url = f"http://127.0.0.1:{self.server.server_port}"

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.server_thread.join(timeout=2)
        self.env.stop()
        self.temp_dir.cleanup()

    def decision(self, **overrides):
        data = {
            "version": 1,
            "id": "decision-1",
            "ref_id": "fall-1",
            "source": "verif",
            "chambre": "chambre12",
            "horodatage": "2026-11-28T15:00:03Z",
            "t_detection": "2026-11-28T15:00:00Z",
            "decision": "alerte_confirmee",
        }
        data.update(overrides)
        return data

    def publish_decision(self, **overrides):
        self.agent._on_decision("site/chambre12/decision", self.decision(**overrides))

    def post(self, path):
        request = Request(f"{self.base_url}{path}", data=b"{}", method="POST")
        try:
            with urlopen(request, timeout=3) as response:
                return response.status, json.loads(response.read())
        except HTTPError as error:
            return error.code, json.loads(error.read())

    def get_event(self):
        with self.agent._connect_db() as db:
            return dict(db.execute("SELECT * FROM notifications").fetchone())

    def test_confirmation_persisted_and_duplicate_ignored(self):
        self.publish_decision()
        self.publish_decision()

        event = self.get_event()
        self.assertEqual(event["decision_id"], "decision-1")
        self.assertEqual(event["ref_id"], "fall-1")
        self.assertEqual(event["chambre"], "chambre12")
        self.assertEqual(event["decision"], "alerte_confirmee")
        self.assertIsNone(event["t_notification"])
        with self.agent._connect_db() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM notifications").fetchone()[0], 1)

    def test_rejected_decision_is_not_returned_as_caregiver_notification(self):
        self.publish_decision(decision="alerte_rejetee")

        with urlopen(f"{self.base_url}/api/events", timeout=3) as response:
            self.assertEqual(json.loads(response.read()), [])
        self.assertEqual(self.get_event()["decision"], "alerte_rejetee")

    def test_decision_from_wrong_source_or_room_is_ignored(self):
        self.publish_decision(source="vision_ch12")
        self.publish_decision(chambre="chambre13")

        with self.agent._connect_db() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM notifications").fetchone()[0], 0)

    def test_first_display_records_time_and_publishes_once(self):
        self.publish_decision()
        self.agent.client.is_connected = Mock(return_value=True)
        self.agent.publish = Mock()

        status, result = self.post("/api/notifications/decision-1/displayed")
        self.assertEqual(status, 200)
        self.assertIsNotNone(result["t_notification"])
        self.assertEqual(self.post("/api/notifications/decision-1/displayed")[0], 200)
        self.assertEqual(self.agent.publish.call_count, 1)
        topic, payload = self.agent.publish.call_args.args[:2]
        self.assertEqual(topic, "site/chambre12/notification")
        self.assertEqual(payload["ref_id"], "fall-1")
        self.assertIn("t_decision", payload)
        self.assertIn("t_notification", payload)

    def test_false_alarm_publishes_contract_cancellation_once(self):
        self.publish_decision()
        self.agent.client.is_connected = Mock(return_value=True)
        self.agent.publish = Mock()

        status, _ = self.post("/api/notifications/decision-1/false-alarm")
        self.assertEqual(status, 200)
        self.assertEqual(self.post("/api/notifications/decision-1/false-alarm")[0], 200)
        self.agent.publish.assert_called_once()
        topic, payload = self.agent.publish.call_args.args[:2]
        self.assertEqual(topic, "site/chambre12/annulation")
        self.assertEqual(payload["ref_id"], "fall-1")
        self.assertEqual(payload["motif"], "fausse_alerte_verifiee")
        self.assertIsNotNone(self.get_event()["cancelled_at"])

    def test_false_alarm_is_not_marked_when_broker_is_offline(self):
        self.publish_decision()
        self.agent.client.is_connected = Mock(return_value=False)

        status, _ = self.post("/api/notifications/decision-1/false-alarm")

        self.assertEqual(status, 503)
        self.assertIsNone(self.get_event()["cancelled_at"])

    def test_technical_alert_is_persisted_and_deduplicated(self):
        alert = {
            "id": "technical-1",
            "source": "supervision",
            "agent_en_panne": "vision_ch12",
            "gravite": "critique",
            "detail": "3 heartbeats manqués",
            "horodatage": "2026-11-28T15:01:00Z",
        }
        self.agent._on_technical_alert("supervision/alerte_technique", alert)
        self.agent._on_technical_alert("supervision/alerte_technique", alert)

        with urlopen(f"{self.base_url}/api/technical-alerts", timeout=3) as response:
            events = json.loads(response.read())
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]["agent_en_panne"], "vision_ch12")
        self.assertEqual(events[0]["gravite"], "critique")


if __name__ == "__main__":
    unittest.main()
