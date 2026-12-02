"""Read-only Firestore access with an in-memory cache.

The dataset is tiny (~1,200 docs), so the hot collections are cached whole at
startup and refreshed only when meta/status changes — checked at most every
5 minutes. All Firestore access is read-only (service account holds
roles/datastore.viewer)."""

from __future__ import annotations

import datetime
import os
import threading
import time

from google.cloud import firestore

PROJECT = os.environ.get("GOOGLE_CLOUD_PROJECT", "ge-standard-trail")
DATABASE = os.environ.get("EXAMMITRA_DB", "exammitra")
REFRESH_CHECK_SECONDS = 300
TZ = datetime.timezone(datetime.timedelta(hours=5, minutes=30), "Asia/Kolkata")

HOT = ("sections", "seating_groups", "rooms", "exam_papers", "faculty",
       "aliases", "departments", "data_gaps")


class Cache:
    def __init__(self):
        self._db = None
        self._lock = threading.Lock()
        self._last_check = 0.0
        self._status_stamp = None
        self.collections: dict[str, dict] = {}
        self.status: dict = {}

    @property
    def db(self):
        if self._db is None:
            self._db = firestore.Client(project=PROJECT, database=DATABASE)
        return self._db

    def _load_all(self):
        for coll in HOT:
            self.collections[coll] = {s.id: s.to_dict() for s in self.db.collection(coll).stream()}
        snap = self.db.collection("meta").document("status").get()
        self.status = snap.to_dict() or {}
        self._status_stamp = _stamp(self.status)

    def ensure_fresh(self):
        """Reload only if meta/status changed; check Firestore at most every 5 min."""
        now = time.monotonic()
        with self._lock:
            if not self.collections:
                self._load_all()
                self._last_check = now
                return
            if now - self._last_check < REFRESH_CHECK_SECONDS:
                return
            self._last_check = now
            snap = self.db.collection("meta").document("status").get()
            status = snap.to_dict() or {}
            if _stamp(status) != self._status_stamp:
                self._load_all()

    # convenience accessors ------------------------------------------------
    def get(self, coll: str) -> dict:
        self.ensure_fresh()
        return self.collections.get(coll, {})

    def last_updated(self) -> str:
        self.ensure_fresh()
        stamps = [v.get("last_updated") for v in self.status.values()
                  if isinstance(v, dict) and v.get("last_updated")]
        if not stamps:
            return "unknown"
        return max(stamps).astimezone(TZ).strftime("%Y-%m-%d %H:%M IST")


def _stamp(status: dict) -> str:
    return "|".join(sorted(f"{k}:{v.get('last_updated')}" for k, v in status.items()
                           if isinstance(v, dict)))


def today_ist() -> datetime.date:
    return datetime.datetime.now(TZ).date()


def parse_date(s: str | None) -> str | None:
    """'today'/'tomorrow' (Asia/Kolkata), YYYY-MM-DD, or DD-MM-YYYY → YYYY-MM-DD."""
    if not s:
        return None
    t = s.strip().lower()
    if t in ("today", "now"):
        return today_ist().isoformat()
    if t == "tomorrow":
        return (today_ist() + datetime.timedelta(days=1)).isoformat()
    for fmt in ("%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y", "%d %b %Y", "%d %B %Y", "%d %B", "%d %b"):
        try:
            d = datetime.datetime.strptime(s.strip(), fmt).date()
            if d.year == 1900:
                d = d.replace(year=2026)
            return d.isoformat()
        except ValueError:
            continue
    return None


CACHE = Cache()
