"""P6: receive verified alerts, show them locally, and report caregiver actions."""

import json
import os
import re
import secrets
import sqlite3
import threading
import time
from contextlib import contextmanager
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlparse
from zoneinfo import ZoneInfo

try:
    from Agent_skeleton.base_agent import BaseAgent, now_iso
except ImportError:  # Docker image copies the shared base module at its root.
    from base_agent import BaseAgent, now_iso

from comm.telegram_bot import TelegramAPIError, TelegramBot


DECISION_TOPIC_RE = re.compile(r"^site/(chambre[0-9]{2,})/decision$")
VISION_PREVIEW_PATH = Path(os.getenv(
    "VISION_PREVIEW_PATH", "/run/vision-preview/latest.jpg"
))

VISION_HTML = """<!doctype html>
<html lang="fr"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Vue Vision P1</title><style>
body{font:16px system-ui,sans-serif;max-width:1100px;margin:2rem auto;padding:0 1rem;color:#17212b;background:#f4f7fa}
main{background:#101820;border-radius:12px;padding:1rem}img{display:block;width:100%;height:auto;max-height:78vh;object-fit:contain;background:#05080a}
a{color:#145b93}.muted{color:#52616b}
</style></head><body><p><a href="/">Retour au tableau des alertes</a></p>
<h1>Vue de l'agent Vision P1</h1>
<p class="muted">Flux de la camera avec les points et les liaisons du squelette detectes par MediaPipe Pose.</p>
<main><img src="/vision/stream.mjpg" alt="En attente du flux camera de P1"></main>
</body></html>"""

INDEX_HTML = r"""<!doctype html>
<html lang="fr"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Alertes de chute — GL3</title>
<style>
body{font:16px system-ui,sans-serif;max-width:1000px;margin:2rem auto;padding:0 1rem;color:#17212b;background:#f4f7fa}
h1{margin-bottom:.3rem}.sub{color:#52616b;margin-top:0}.card{background:white;border:1px solid #d7e0e7;border-radius:10px;padding:1rem;margin:1rem 0;box-shadow:0 2px 8px #1020300c}
.top{display:flex;justify-content:space-between;gap:1rem;align-items:center}.tag{font-size:.85rem;padding:.25rem .55rem;border-radius:1rem;background:#fff1d6;color:#704c00}
button{padding:.55rem .8rem;border:0;border-radius:6px;cursor:pointer;font-weight:600;margin:.25rem}.ack{background:#dceeff;color:#12446b}.false{background:#ffe1df;color:#8b1d17}
.muted{color:#60717c;font-size:.9rem}.empty{padding:2rem;text-align:center;color:#60717c}
</style></head><body>
<h1>Alertes de chute</h1><p class="sub">Tableau local de communication soignant · GL3</p>
<div id="connection" class="card">Connexion au service…</div><main id="events"></main>
<h2>Alertes techniques</h2><section id="technical" class="card empty">Chargement des alertes techniques…</section>
<script>
const list=document.querySelector('#events'),conn=document.querySelector('#connection'),technical=document.querySelector('#technical'),seen=new Set();
function esc(s){if(typeof s==='string'&&/^\d{4}-\d\d-\d\dT/.test(s)){const d=new Date(s);if(!Number.isNaN(d.getTime()))s=new Intl.DateTimeFormat('fr-FR',{dateStyle:'short',timeStyle:'medium',timeZone:'Africa/Tunis'}).format(d)}return String(s??'').replace(/[&<>\"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','\"':'&quot;',"'":'&#39;'}[c]))}
function card(e){if(seen.has(e.decision_id))return;seen.add(e.decision_id);const el=document.createElement('article');el.className='card';el.id='event-'+e.decision_id;
el.innerHTML=`<div class="top"><strong>Chute confirmée — ${esc(e.chambre)}</strong><span class="tag">${e.cancelled_at?'Fausse alerte signalée':e.acknowledged_at?'Acquittée':'À traiter'}</span></div><p>Détection : ${esc(e.t_detection||'inconnue')}</p><p class="muted">Référence : ${esc(e.ref_id)}</p><p class="muted">Notification affichée : ${esc(e.t_notification||'en attente')}</p><button class="ack">Acquitter</button><button class="false">Signaler une fausse alerte</button>`;
el.querySelector('.ack').onclick=()=>act(e.decision_id,'ack');el.querySelector('.false').onclick=()=>{if(confirm('Confirmer cette fausse alerte ? Une annulation sera transmise à P2.'))act(e.decision_id,'false-alarm')};list.prepend(el);
if(!e.t_notification){const displayed=()=>fetch(`/api/notifications/${encodeURIComponent(e.decision_id)}/displayed`,{method:'POST'}).then(r=>{if(!r.ok)setTimeout(displayed,2000)}).catch(()=>setTimeout(displayed,2000));displayed()}
}
async function act(id,action){const r=await fetch(`/api/notifications/${encodeURIComponent(id)}/${action}`,{method:'POST'});const d=await r.json();if(!r.ok){alert(d.error||'Action impossible');return}location.reload()}
function connectStream(){const stream=new EventSource('/events');stream.onopen=()=>{conn.textContent='Service connecté · les nouvelles alertes arrivent en direct.'};stream.onerror=()=>{conn.textContent='Reconnexion au service…'};stream.addEventListener('notification',e=>{const d=JSON.parse(e.data);const empty=list.querySelector('.empty');if(empty)empty.remove();card(d)})}
fetch('/api/events').then(r=>r.json()).then(es=>{list.replaceChildren();if(!es.length)list.innerHTML='<div class="card empty">Aucune alerte confirmée pour le moment.</div>';es.forEach(card)}).catch(()=>{}).finally(connectStream);
function loadTechnical(){fetch('/api/technical-alerts').then(r=>r.json()).then(es=>{if(!es.length){technical.className='card empty';technical.textContent='Aucune alerte technique.';return}technical.className='';technical.innerHTML=es.map(e=>`<article class="card"><strong>${esc(e.gravite)} — ${esc(e.agent_en_panne)}</strong><p>${esc(e.detail||'')}</p><span class="muted">${esc(e.horodatage)}</span></article>`).join('')}).catch(()=>{technical.textContent='Service technique indisponible.'})}
loadTechnical();setInterval(loadTechnical,2000);
</script></body></html>"""


class CommunicationAgent(BaseAgent):
    def __init__(self):
        super().__init__(name="comm")
        self.db_path = os.getenv("COMM_DB_PATH", os.path.join(os.path.dirname(__file__), "comm.sqlite"))
        self._server = None
        self._server_thread = None
        self._telegram_thread = None
        self._telegram_stop = threading.Event()
        self._telegram_offset = None
        self.telegram = TelegramBot()
        self._init_db()

    @contextmanager
    def _connect_db(self):
        connection = sqlite3.connect(self.db_path, timeout=10)
        connection.row_factory = sqlite3.Row
        try:
            with connection:
                yield connection
        finally:
            connection.close()

    def _init_db(self):
        os.makedirs(os.path.dirname(os.path.abspath(self.db_path)), exist_ok=True)
        with self._connect_db() as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.execute(
                """CREATE TABLE IF NOT EXISTS notifications (
                    row_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    decision_id TEXT NOT NULL UNIQUE,
                    ref_id TEXT NOT NULL,
                    chambre TEXT NOT NULL,
                    decision TEXT NOT NULL,
                    t_detection TEXT,
                    t_decision TEXT NOT NULL,
                    t_notification TEXT,
                    acknowledged_at TEXT,
                    cancelled_at TEXT
                )"""
            )
            db.execute(
                """CREATE TABLE IF NOT EXISTS technical_alerts (
                    row_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    alert_id TEXT NOT NULL UNIQUE,
                    agent_en_panne TEXT NOT NULL,
                    gravite TEXT NOT NULL,
                    detail TEXT NOT NULL,
                    horodatage TEXT NOT NULL
                )"""
            )
            db.execute(
                """CREATE TABLE IF NOT EXISTS telegram_deliveries (
                    decision_id TEXT NOT NULL,
                    chat_id TEXT NOT NULL,
                    status TEXT NOT NULL,
                    provider_message_id TEXT,
                    error TEXT,
                    updated_at TEXT NOT NULL,
                    PRIMARY KEY (decision_id, chat_id)
                )"""
            )
            db.execute(
                """CREATE TABLE IF NOT EXISTS telegram_actions (
                    code TEXT PRIMARY KEY,
                    decision_id TEXT NOT NULL,
                    chat_id TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    used_at TEXT
                )"""
            )
            db.execute(
                """CREATE TABLE IF NOT EXISTS telegram_state (
                    name TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                )"""
            )
            offset = db.execute(
                "SELECT value FROM telegram_state WHERE name='update_offset'"
            ).fetchone()
            if offset:
                self._telegram_offset = int(offset["value"])
    def setup(self):
        self.subscribe("site/+/decision", self._on_decision, qos=1)
        self.subscribe("supervision/alerte_technique", self._on_technical_alert, qos=1)
        host = os.getenv("DASHBOARD_HOST", "0.0.0.0")
        port = int(os.getenv("DASHBOARD_PORT", "8080"))
        self._server = ThreadingHTTPServer((host, port), self._handler_type())
        self._server.agent = self
        self._server.daemon_threads = True
        self._server_thread = threading.Thread(target=self._server.serve_forever, daemon=True)
        self._server_thread.start()
        self.log.info("Tableau de bord local disponible sur %s:%s", host, port)
        if self.telegram.enabled:
            self._telegram_thread = threading.Thread(
                target=self._poll_telegram_updates,
                daemon=True,
                name="telegram-updates",
            )
            self._telegram_thread.start()
            self.log.info("Telegram actif pour %d conversation(s)", len(self.telegram.chat_ids))
        else:
            self.log.info("Telegram inactif : bot ou conversations non configurés")

    def _on_decision(self, topic, data):
        match = DECISION_TOPIC_RE.fullmatch(topic)
        if not match:
            return
        room = match.group(1)
        if data.get("source") != "verif" or data.get("chambre") != room:
            self.log.warning("Décision/topic incohérent sur %s", topic)
            return
        if data.get("decision") not in ("alerte_confirmee", "alerte_rejetee"):
            self.log.warning("Décision inconnue sur %s", topic)
            return
        decision_id = data.get("id")
        fall_id = data.get("ref_id")
        if not isinstance(decision_id, str) or not decision_id or not isinstance(fall_id, str) or not fall_id:
            self.log.warning("Décision sans id/ref_id sur %s", topic)
            return
        detected = data.get("t_detection")
        try:
            with self._connect_db() as db:
                inserted = db.execute(
                    """INSERT OR IGNORE INTO notifications
                       (decision_id, ref_id, chambre, decision, t_detection, t_decision)
                       VALUES (?, ?, ?, ?, ?, ?)""",
                    (decision_id, fall_id, room, data["decision"], detected, data.get("horodatage") or now_iso()),
                ).rowcount
            if inserted and data["decision"] == "alerte_confirmee" and self.telegram.enabled:
                threading.Thread(
                    target=self._dispatch_telegram_alert,
                    args=(decision_id,),
                    daemon=True,
                    name=f"telegram-alert-{decision_id}",
                ).start()
        except sqlite3.Error:
            self.log.exception("Impossible d'enregistrer la décision %s", decision_id)

    @staticmethod
    def _local_detection_time(value):
        if not value:
            return "heure inconnue"
        try:
            parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
            return parsed.astimezone(ZoneInfo("Africa/Tunis")).strftime("%d/%m/%Y %H:%M:%S")
        except (AttributeError, ValueError, OSError):
            return str(value)

    def _dispatch_telegram_alert(self, decision_id):
        with self._connect_db() as db:
            row = db.execute(
                "SELECT * FROM notifications WHERE decision_id=?",
                (decision_id,),
            ).fetchone()
        event = dict(row) if row else None
        if not event or not self.telegram.enabled:
            return
        for chat_id in self.telegram.chat_ids:
            with self._connect_db() as db:
                previous = db.execute(
                    "SELECT status FROM telegram_deliveries WHERE decision_id=? AND chat_id=?",
                    (decision_id, chat_id),
                ).fetchone()
                if previous and previous["status"] in ("sent", "sending"):
                    continue
                code = secrets.token_hex(4).upper()
                db.execute(
                    "DELETE FROM telegram_actions WHERE decision_id=? AND chat_id=?",
                    (decision_id, chat_id),
                )
                db.execute(
                    "INSERT INTO telegram_actions (code, decision_id, chat_id, created_at) VALUES (?, ?, ?, ?)",
                    (code, decision_id, chat_id, now_iso()),
                )
                db.execute(
                    """INSERT INTO telegram_deliveries
                       (decision_id, chat_id, status, updated_at)
                       VALUES (?, ?, 'sending', ?)
                       ON CONFLICT(decision_id, chat_id) DO UPDATE SET
                         status='sending', error=NULL, updated_at=excluded.updated_at""",
                    (decision_id, chat_id, now_iso()),
                )
            try:
                result = self.telegram.send_fall_alert(
                    chat_id,
                    event["chambre"],
                    self._local_detection_time(event["t_detection"]),
                    code,
                )
            except TelegramAPIError as exc:
                with self._connect_db() as db:
                    db.execute(
                        """UPDATE telegram_deliveries SET status='failed', error=?, updated_at=?
                           WHERE decision_id=? AND chat_id=?""",
                        (str(exc)[:120], now_iso(), decision_id, chat_id),
                    )
                self.log.error("Telegram delivery failed for alert %s: %s", decision_id, exc)
            else:
                message_id = (result or {}).get("message_id")
                with self._connect_db() as db:
                    db.execute(
                        """UPDATE telegram_deliveries SET status='sent', provider_message_id=?,
                           error=NULL, updated_at=? WHERE decision_id=? AND chat_id=?""",
                        (str(message_id) if message_id is not None else None, now_iso(), decision_id, chat_id),
                    )
                self.log.info("Telegram alert sent for %s", decision_id)

    def _poll_telegram_updates(self):
        while self.running and not self._telegram_stop.is_set():
            try:
                updates = self.telegram.get_updates(self._telegram_offset)
            except TelegramAPIError as exc:
                self.log.warning("Telegram polling unavailable: %s", exc)
                self._telegram_stop.wait(5)
                continue
            for update in updates:
                if not isinstance(update, dict) or not isinstance(update.get("update_id"), int):
                    continue
                self._handle_telegram_update(update)
                self._telegram_offset = update["update_id"] + 1
                with self._connect_db() as db:
                    db.execute(
                        """INSERT INTO telegram_state (name, value) VALUES ('update_offset', ?)
                           ON CONFLICT(name) DO UPDATE SET value=excluded.value""",
                        (str(self._telegram_offset),),
                    )

    def _handle_telegram_update(self, update):
        query = update.get("callback_query")
        if not isinstance(query, dict):
            return
        callback_id = query.get("id")
        message = query.get("message") or {}
        chat = message.get("chat") or {}
        chat_id = str(chat.get("id", ""))
        data = query.get("data", "")
        match = re.fullmatch(r"FALSE:([A-Fa-f0-9]{8})", str(data))
        message_text = "Action invalide ou conversation non autorisée."
        if chat_id in self.telegram.chat_ids and match:
            result = self._apply_telegram_false_alarm(chat_id, match.group(1).upper())
            if result["status"] == 200:
                message_text = "Fausse alerte transmise à P2."
            elif result["status"] == 503:
                message_text = "Broker indisponible ; réessayez."
        if callback_id:
            try:
                self.telegram.answer_callback(callback_id, message_text)
            except TelegramAPIError as exc:
                self.log.warning("Could not acknowledge Telegram button: %s", exc)

    def _apply_telegram_false_alarm(self, chat_id, code):
        with self._connect_db() as db:
            action = db.execute(
                "SELECT * FROM telegram_actions WHERE code=? AND chat_id=?",
                (code, chat_id),
            ).fetchone()
        if not action:
            return {"status": 404}
        if action["used_at"]:
            return {"status": 200}
        result = self._report_false_alarm(action["decision_id"])
        if result["status"] == 200:
            with self._connect_db() as db:
                db.execute(
                    "UPDATE telegram_actions SET used_at=COALESCE(used_at, ?) WHERE code=?",
                    (now_iso(), code),
                )
        return result

    def _report_false_alarm(self, decision_id):
        with self._connect_db() as db:
            row = db.execute(
                "SELECT * FROM notifications WHERE decision_id=?",
                (decision_id,),
            ).fetchone()
        event = dict(row) if row else None
        if not event or event["decision"] != "alerte_confirmee":
            return {"status": 404, "body": {"error": "Alerte confirmée introuvable"}}
        if event["cancelled_at"]:
            return {"status": 200, "body": {"ok": True, "already_cancelled": True}}
        if not self.client.is_connected():
            return {"status": 503, "body": {"error": "Broker indisponible; annulation non transmise"}}
        with self._connect_db() as db:
            claimed = db.execute(
                "UPDATE notifications SET cancelled_at=? WHERE decision_id=? AND cancelled_at IS NULL",
                (now_iso(), decision_id),
            )
        if claimed.rowcount:
            payload = {
                "ref_id": event["ref_id"],
                "chambre": event["chambre"],
                "motif": "fausse_alerte_verifiee",
            }
            self.publish(f"site/{event['chambre']}/annulation", payload, qos=1)
        return {"status": 200, "body": {"ok": True}}

    def _on_technical_alert(self, topic, data):
        if topic != "supervision/alerte_technique" or data.get("source") != "supervision":
            self.log.warning("Alerte technique/topic incohérent sur %s", topic)
            return
        alert_id = data.get("id")
        agent_down = data.get("agent_en_panne")
        severity = data.get("gravite")
        if not all(isinstance(value, str) and value for value in (alert_id, agent_down, severity)):
            self.log.warning("Alerte technique incomplète sur %s", topic)
            return
        try:
            with self._connect_db() as db:
                db.execute(
                    """INSERT OR IGNORE INTO technical_alerts
                       (alert_id, agent_en_panne, gravite, detail, horodatage)
                       VALUES (?, ?, ?, ?, ?)""",
                    (alert_id, agent_down, severity, str(data.get("detail", "")), data.get("horodatage") or now_iso()),
                )
        except sqlite3.Error:
            self.log.exception("Impossible d'enregistrer l'alerte technique %s", alert_id)

    @staticmethod
    def _handler_type():
        class Handler(BaseHTTPRequestHandler):
            server_version = "GL3Comm/1.0"

            def log_message(self, fmt, *args):
                self.server.agent.log.info("HTTP %s - %s", self.address_string(), fmt % args)

            def _send(self, status, payload, content_type="application/json; charset=utf-8"):
                body = payload.encode("utf-8") if isinstance(payload, str) else json.dumps(payload, ensure_ascii=False).encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", content_type)
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.send_header("X-Content-Type-Options", "nosniff")
                self.end_headers()
                self.wfile.write(body)

            def _event(self, decision_id):
                with self.server.agent._connect_db() as db:
                    row = db.execute("SELECT * FROM notifications WHERE decision_id=?", (decision_id,)).fetchone()
                return dict(row) if row else None

            def do_GET(self):
                path = urlparse(self.path).path
                if path == "/vision":
                    return self._send(200, VISION_HTML, "text/html; charset=utf-8")
                if path == "/vision/stream.mjpg":
                    return self._stream_vision()
                if path == "/":
                    return self._send(200, INDEX_HTML, "text/html; charset=utf-8")
                if path == "/healthz":
                    return self._send(200, {"ok": True})
                if path == "/api/events":
                    with self.server.agent._connect_db() as db:
                        rows = db.execute(
                            "SELECT * FROM notifications WHERE decision='alerte_confirmee' ORDER BY row_id DESC LIMIT 200"
                        ).fetchall()
                    return self._send(200, [dict(row) for row in rows])
                if path == "/api/technical-alerts":
                    with self.server.agent._connect_db() as db:
                        rows = db.execute("SELECT * FROM technical_alerts ORDER BY row_id DESC LIMIT 200").fetchall()
                    return self._send(200, [dict(row) for row in rows])
                if path == "/events":
                    return self._stream_events()
                return self._send(404, {"error": "Introuvable"})

            def _stream_vision(self):
                self.send_response(200)
                self.send_header("Content-Type", "multipart/x-mixed-replace; boundary=frame")
                self.send_header("Cache-Control", "no-store")
                self.send_header("Connection", "close")
                self.end_headers()
                last_mtime = None
                try:
                    while self.server.agent.running:
                        try:
                            stat = VISION_PREVIEW_PATH.stat()
                            if stat.st_mtime_ns != last_mtime:
                                image = VISION_PREVIEW_PATH.read_bytes()
                                self.wfile.write(
                                    b"--frame\r\nContent-Type: image/jpeg\r\n"
                                    + f"Content-Length: {len(image)}\r\n\r\n".encode()
                                    + image + b"\r\n"
                                )
                                self.wfile.flush()
                                last_mtime = stat.st_mtime_ns
                        except FileNotFoundError:
                            pass
                        time.sleep(0.1)
                except (BrokenPipeError, ConnectionResetError, OSError):
                    return

            def _stream_events(self):
                try:
                    after = int(self.headers.get("Last-Event-ID", "0"))
                except ValueError:
                    after = 0
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream; charset=utf-8")
                self.send_header("Cache-Control", "no-cache")
                self.send_header("Connection", "keep-alive")
                self.end_headers()
                last_ping = time.monotonic()
                try:
                    while self.server.agent.running:
                        with self.server.agent._connect_db() as db:
                            rows = db.execute(
                                "SELECT * FROM notifications WHERE decision='alerte_confirmee' AND row_id>? ORDER BY row_id",
                                (after,),
                            ).fetchall()
                        for row in rows:
                            event = dict(row)
                            data = json.dumps(event, ensure_ascii=False)
                            self.wfile.write(f"id: {event['row_id']}\nevent: notification\ndata: {data}\n\n".encode("utf-8"))
                            self.wfile.flush()
                            after = event["row_id"]
                        if time.monotonic() - last_ping >= 15:
                            self.wfile.write(b": keepalive\n\n")
                            self.wfile.flush()
                            last_ping = time.monotonic()
                        time.sleep(0.25)
                except (BrokenPipeError, ConnectionResetError, OSError):
                    return

            def do_POST(self):
                path = urlparse(self.path).path
                parts = path.strip("/").split("/")
                if len(parts) != 4 or parts[:2] != ["api", "notifications"]:
                    return self._send(404, {"error": "Introuvable"})
                decision_id, action = unquote(parts[2]), parts[3]
                event = self._event(decision_id)
                if not event or event["decision"] != "alerte_confirmee":
                    return self._send(404, {"error": "Alerte confirmée introuvable"})
                agent = self.server.agent
                if action == "displayed":
                    if not agent.client.is_connected():
                        return self._send(503, {"error": "Broker indisponible; horodatage en attente"})
                    with agent._connect_db() as db:
                        updated = db.execute(
                            "UPDATE notifications SET t_notification=? WHERE decision_id=? AND t_notification IS NULL",
                            (now_iso(), decision_id),
                        )
                    event = self._event(decision_id)
                    if updated.rowcount:
                        agent.publish(
                            f"site/{event['chambre']}/notification",
                            {
                                "ref_id": event["ref_id"],
                                "t_detection": event["t_detection"],
                                "t_decision": event["t_decision"],
                                "t_notification": event["t_notification"],
                            },
                            qos=1,
                        )
                    return self._send(200, {"ok": True, "t_notification": event["t_notification"]})
                if action == "ack":
                    with agent._connect_db() as db:
                        db.execute(
                            "UPDATE notifications SET acknowledged_at=COALESCE(acknowledged_at, ?) WHERE decision_id=?",
                            (now_iso(), decision_id),
                        )
                    return self._send(200, {"ok": True})
                if action == "false-alarm":
                    result = agent._report_false_alarm(decision_id)
                    return self._send(result["status"], result.get("body", {}))
                return self._send(404, {"error": "Action inconnue"})

        return Handler

    def on_stop(self):
        self._telegram_stop.set()
        if self._server:
            self._server.shutdown()
            self._server.server_close()

if __name__ == "__main__":
    CommunicationAgent().run()
