"""Where the certification agent keeps people, paths, snapshots, questions and attempts.

Two backends with the same methods: `MemoryStore` for tests and local runs, and
`FirestoreStore` for the deployed agent. Session state holds only one
conversation, so it cannot hold 8,000 students' progress.

Collections (Firestore):
  people/{email}                       roster row; profile_url once registered
  people/{email}/snapshots/{auto}      one profile read: points, badges, taken_on
  paths/{path_id}                      a learning path and its courses
  questions/{auto}                     question bank: source + status + answer key
  attempts/{auto}                      a quiz attempt and its grading

Dates are stored as ISO strings so nothing depends on a backend's timezone.
"""

import copy
import itertools
import os
from datetime import date


def _email(value: str) -> str:
    return value.strip().lower()


def _to_doc(snapshot: dict) -> dict:
    doc = dict(snapshot)
    doc["taken_on"] = snapshot["taken_on"].isoformat()
    return doc


def _from_doc(doc: dict) -> dict:
    snapshot = dict(doc)
    snapshot["taken_on"] = date.fromisoformat(doc["taken_on"])
    return snapshot


class MemoryStore:
    def __init__(self):
        self._people: dict[str, dict] = {}
        self._snapshots: dict[str, list[dict]] = {}
        self._paths: dict[str, dict] = {}
        self._questions: dict[str, dict] = {}
        self._attempts: dict[str, dict] = {}
        self._windows: dict[str, dict] = {}
        self._ids = itertools.count(1)

    def _new_id(self, prefix: str) -> str:
        return f"{prefix}{next(self._ids)}"

    # people
    def upsert_person(self, person: dict) -> None:
        email = _email(person["email"])
        current = self._people.get(email, {})
        self._people[email] = {**current, **person, "email": email}

    def get_person(self, email: str) -> dict | None:
        person = self._people.get(_email(email))
        return copy.deepcopy(person) if person else None

    def list_people(self, role: str, section: str | None = None) -> list[dict]:
        return [copy.deepcopy(p) for _, p in sorted(self._people.items())
                if p.get("role") == role
                and (section is None or p.get("section") == section)]

    def set_profile_url(self, email: str, url: str) -> None:
        self._people[_email(email)]["profile_url"] = url

    # snapshots
    def add_snapshot(self, email: str, snapshot: dict) -> None:
        self._snapshots.setdefault(_email(email), []).append(_to_doc(snapshot))

    def snapshots(self, email: str, limit: int = 20) -> list[dict]:
        docs = sorted(self._snapshots.get(_email(email), []),
                      key=lambda d: d["taken_on"], reverse=True)
        return [_from_doc(d) for d in docs[:limit]]

    # paths
    def save_path(self, path: dict) -> None:
        self._paths[str(path["id"])] = copy.deepcopy(path)

    def get_path(self, path_id: str) -> dict | None:
        path = self._paths.get(str(path_id))
        return copy.deepcopy(path) if path else None

    def list_paths(self) -> list[dict]:
        return [copy.deepcopy(p) for _, p in sorted(self._paths.items())]

    # questions
    def add_questions(self, questions: list[dict]) -> list[str]:
        ids = []
        for question in questions:
            qid = self._new_id("q")
            self._questions[qid] = {**copy.deepcopy(question), "id": qid}
            ids.append(qid)
        return ids

    def get_question(self, qid: str) -> dict | None:
        question = self._questions.get(qid)
        return copy.deepcopy(question) if question else None

    def list_questions(self, course_id: str, statuses: tuple) -> list[dict]:
        return [copy.deepcopy(q) for q in self._questions.values()
                if q["course_id"] == str(course_id) and q["status"] in statuses]

    def set_question_status(self, ids: list[str], status: str, by: str) -> None:
        for qid in ids:
            self._questions[qid]["status"] = status
            self._questions[qid][f"{status}_by"] = _email(by)

    # attempts
    def create_attempt(self, attempt: dict) -> str:
        attempt_id = self._new_id("a")
        self._attempts[attempt_id] = {**copy.deepcopy(attempt), "id": attempt_id}
        return attempt_id

    def get_attempt(self, attempt_id: str) -> dict | None:
        attempt = self._attempts.get(attempt_id)
        return copy.deepcopy(attempt) if attempt else None

    def update_attempt(self, attempt_id: str, changes: dict) -> None:
        self._attempts[attempt_id].update(copy.deepcopy(changes))

    def list_attempts(self, email: str, course_id: str, mode: str) -> list[dict]:
        return [copy.deepcopy(a) for a in self._attempts.values()
                if a["email"] == _email(email) and a["course_id"] == str(course_id)
                and a["mode"] == mode]

    def list_course_attempts(self, course_id: str, mode: str) -> list[dict]:
        return [copy.deepcopy(a) for a in self._attempts.values()
                if a["course_id"] == str(course_id) and a["mode"] == mode]

    # graded-quiz windows, one per course
    def save_window(self, course_id: str, window: dict) -> None:
        self._windows[str(course_id)] = copy.deepcopy(window)

    def get_window(self, course_id: str) -> dict | None:
        window = self._windows.get(str(course_id))
        return copy.deepcopy(window) if window else None


class FirestoreStore:
    """Same methods as MemoryStore, backed by Firestore."""

    def __init__(self, project: str, database: str = "(default)"):
        from google.cloud import firestore  # imported here so tests need no GCP

        self._db = firestore.Client(project=project, database=database)
        self._query = firestore.Query

    def _people(self):
        return self._db.collection("people")

    def upsert_person(self, person: dict) -> None:
        email = _email(person["email"])
        self._people().document(email).set({**person, "email": email}, merge=True)

    def get_person(self, email: str) -> dict | None:
        doc = self._people().document(_email(email)).get()
        return doc.to_dict() if doc.exists else None

    def list_people(self, role: str, section: str | None = None) -> list[dict]:
        query = self._people().where("role", "==", role)
        if section is not None:
            query = query.where("section", "==", section)
        return sorted((d.to_dict() for d in query.stream()), key=lambda p: p["email"])

    def set_profile_url(self, email: str, url: str) -> None:
        self._people().document(_email(email)).update({"profile_url": url})

    def add_snapshot(self, email: str, snapshot: dict) -> None:
        self._people().document(_email(email)).collection("snapshots").add(_to_doc(snapshot))

    def snapshots(self, email: str, limit: int = 20) -> list[dict]:
        query = (self._people().document(_email(email)).collection("snapshots")
                 .order_by("taken_on", direction=self._query.DESCENDING).limit(limit))
        return [_from_doc(d.to_dict()) for d in query.stream()]

    def save_path(self, path: dict) -> None:
        self._db.collection("paths").document(str(path["id"])).set(path)

    def get_path(self, path_id: str) -> dict | None:
        doc = self._db.collection("paths").document(str(path_id)).get()
        return doc.to_dict() if doc.exists else None

    def list_paths(self) -> list[dict]:
        return sorted((d.to_dict() for d in self._db.collection("paths").stream()),
                      key=lambda p: p["id"])

    def add_questions(self, questions: list[dict]) -> list[str]:
        batch = self._db.batch()
        ids = []
        for question in questions:
            ref = self._db.collection("questions").document()
            batch.set(ref, {**question, "id": ref.id})
            ids.append(ref.id)
        batch.commit()
        return ids

    def get_question(self, qid: str) -> dict | None:
        doc = self._db.collection("questions").document(qid).get()
        return doc.to_dict() if doc.exists else None

    def list_questions(self, course_id: str, statuses: tuple) -> list[dict]:
        query = (self._db.collection("questions")
                 .where("course_id", "==", str(course_id))
                 .where("status", "in", list(statuses)))
        return [d.to_dict() for d in query.stream()]

    def set_question_status(self, ids: list[str], status: str, by: str) -> None:
        batch = self._db.batch()
        for qid in ids:
            batch.update(self._db.collection("questions").document(qid),
                         {"status": status, f"{status}_by": _email(by)})
        batch.commit()

    def create_attempt(self, attempt: dict) -> str:
        ref = self._db.collection("attempts").document()
        ref.set({**attempt, "id": ref.id})
        return ref.id

    def get_attempt(self, attempt_id: str) -> dict | None:
        doc = self._db.collection("attempts").document(attempt_id).get()
        return doc.to_dict() if doc.exists else None

    def update_attempt(self, attempt_id: str, changes: dict) -> None:
        self._db.collection("attempts").document(attempt_id).update(changes)

    def list_attempts(self, email: str, course_id: str, mode: str) -> list[dict]:
        query = (self._db.collection("attempts")
                 .where("email", "==", _email(email))
                 .where("course_id", "==", str(course_id))
                 .where("mode", "==", mode))
        return [d.to_dict() for d in query.stream()]

    def list_course_attempts(self, course_id: str, mode: str) -> list[dict]:
        query = (self._db.collection("attempts")
                 .where("course_id", "==", str(course_id))
                 .where("mode", "==", mode))
        return [d.to_dict() for d in query.stream()]

    def save_window(self, course_id: str, window: dict) -> None:
        self._db.collection("windows").document(str(course_id)).set(window)

    def get_window(self, course_id: str) -> dict | None:
        doc = self._db.collection("windows").document(str(course_id)).get()
        return doc.to_dict() if doc.exists else None


_store = None


def get_store():
    """The process-wide store: Firestore when configured, else in-memory seeded with sample data."""
    global _store
    if _store is None:
        project = os.environ.get("CERT_FIRESTORE_PROJECT")
        if project:
            _store = FirestoreStore(project, os.environ.get("CERT_FIRESTORE_DATABASE", "(default)"))
        else:
            from .sample_data import seed

            _store = MemoryStore()
            seed(_store)
    return _store
