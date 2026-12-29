"""Centralized feature store: offline/online feature values in SQLite.

Features are stored as (entity, feature, value, event_time, source)
events so training can request point-in-time-correct values and online
scoring can materialize the latest value per entity.
"""
import json
import sqlite3
import time
from pathlib import Path


class FeatureStore:
    def __init__(self, path="backend/feature_store.db"):
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(path)
        self.db.execute("""CREATE TABLE IF NOT EXISTS feature_events(
            entity_id TEXT, feature TEXT, value TEXT,
            event_time REAL, source TEXT)""")
        self.db.execute("""CREATE INDEX IF NOT EXISTS idx_fe
            ON feature_events(entity_id, feature, event_time)""")
        self.db.commit()

    def ingest(self, entity_id, features: dict, source="pipeline",
               event_time=None):
        ts = event_time if event_time is not None else time.time()
        self.db.executemany(
            "INSERT INTO feature_events VALUES (?,?,?,?,?)",
            [(str(entity_id), k, json.dumps(v), ts, source)
             for k, v in features.items()])
        self.db.commit()
        return len(features)

    def ingest_frame(self, df, id_col, source="pipeline"):
        ts = time.time()
        rows = []
        for _, row in df.iterrows():
            for col in df.columns:
                if col != id_col:
                    rows.append((str(row[id_col]), col,
                                 json.dumps(row[col], default=str),
                                 ts, source))
        self.db.executemany(
            "INSERT INTO feature_events VALUES (?,?,?,?,?)", rows)
        self.db.commit()
        return len(rows)

    def latest(self, entity_id):
        rows = self.db.execute(
            """SELECT feature, value FROM feature_events
               WHERE entity_id=? ORDER BY event_time""",
            (str(entity_id),)).fetchall()
        out = {}
        for feature, value in rows:  # last write wins per feature
            out[feature] = json.loads(value)
        return out

    def point_in_time(self, entity_id, as_of):
        rows = self.db.execute(
            """SELECT feature, value FROM feature_events
               WHERE entity_id=? AND event_time<=? ORDER BY event_time""",
            (str(entity_id), as_of)).fetchall()
        out = {}
        for feature, value in rows:
            out[feature] = json.loads(value)
        return out

    def stats(self):
        entities, events = self.db.execute(
            "SELECT COUNT(DISTINCT entity_id), COUNT(*) FROM feature_events"
        ).fetchone()
        return {"entities": entities, "feature_events": events}
