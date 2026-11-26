
# gestion des alertes de chutes: hetha chnowa ysir ki yabda l broker injoignable, l'agent y7ot les alertes fi queue.db w ki ywalli l broker mconnecté, y3ayet l flush_queue li t7awel t3ayet l broker w t3ayet l alertes li fi queue

import sqlite3, threading, json

class OfflineQueue:
    """File persistante : survit à un redémarrage de l'agent."""
    def __init__(self, path="queue.db"):
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.lock = threading.Lock()   # plusieurs threads y accèdent
        self.db.execute("""CREATE TABLE IF NOT EXISTS pending(
            seq INTEGER PRIMARY KEY AUTOINCREMENT,
            topic TEXT NOT NULL, payload TEXT NOT NULL, qos INTEGER NOT NULL)""")
        self.db.commit()
    ''' 4 hajet ynajmou ysirou l alerte: push , peek, delete, count  '''  

    def push(self, topic, msg: dict, qos):
        with self.lock:
            self.db.execute("INSERT INTO pending(topic,payload,qos) VALUES(?,?,?)",
                            (topic, json.dumps(msg, ensure_ascii=False), qos))
            self.db.commit()

    def peek(self, limit=50):
        with self.lock:
            return self.db.execute(
                "SELECT seq,topic,payload,qos FROM pending ORDER BY seq LIMIT ?",
                (limit,)).fetchall()

    def delete(self, seq):
        with self.lock:
            self.db.execute("DELETE FROM pending WHERE seq=?", (seq,))
            self.db.commit()

    def count(self):
        with self.lock:
            return self.db.execute("SELECT COUNT(*) FROM pending").fetchone()[0]