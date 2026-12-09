"""Firestore adapter. Layout: ../../../docs/firestore_schema.md.

Reads only: meta/published, the published term's name, and documents under that version.
"""
from ..names import faculty_key
from .base import TimetableRepository

DAYS = {"MON": "Monday", "TUE": "Tuesday", "WED": "Wednesday", "THU": "Thursday",
        "FRI": "Friday", "SAT": "Saturday"}
ORDER = {name: n for n, name in enumerate(DAYS.values())}


class FirestoreRepository(TimetableRepository):
    def __init__(self, client):
        self.db = client
        self._cache = (None, None)

    def _published(self):
        """The published version's data. One read per call; the rest only when the pointer changes.
        Safe to keep: published versions never change, and publishing or rollback rewrites the pointer."""
        pointer = self.db.document("meta/published").get()
        if not pointer.exists:
            raise LookupError("No published timetable.")
        pointer = pointer.to_dict()
        key = (pointer["termId"], pointer["versionNo"], pointer.get("publishedAt"))
        cached_key, data = self._cache
        if cached_key != key:
            data = self._load(pointer["termId"], pointer["versionNo"])
            self._cache = (key, data)
        return data

    def _load(self, term_id, number):
        term = f"terms/{term_id}"
        path = f"{term}/versions/{number}"
        info, version = self.db.document(term).get(), self.db.document(path).get()
        if not (info.exists and version.exists):
            raise LookupError(f"Published version {term_id}/{number} is missing.")
        data = {name: {d.id: d.to_dict() for d in self.db.collection(f"{path}/{name}").stream()}
                for name in ("sections", "faculty", "subjects", "periodGrids")}
        data["term"], data["version"] = info.to_dict(), version.to_dict()
        data["slots"] = sorted((slot for code, section in data["sections"].items()
                                for slot in self._week(data, code, section)),
                               key=lambda s: (ORDER[s["day"]], s["start_time"], s["section"]))
        return data

    @staticmethod
    def _week(data, code, section):
        """A lab block is stored once; answers list one slot per period."""
        times = {p["no"]: p for p in data["periodGrids"][section["periodGridId"]]["periods"]}
        for block in section.get("classes", []):
            rooms = block.get("rooms", [])
            only = block.get("batch")  # set when just one batch attends this session
            by_batch = {r["batch"]: r["roomId"] for r in rooms if r["batch"]}
            room = "/".join(r["roomId"] for r in rooms if not r["batch"]) or None
            if only:
                room, by_batch = "/".join(r["roomId"] for r in rooms) or None, {}
            teachers = sorted((t for t in section.get("teaching", []) if t["subjectId"] == block["subjectId"]
                               and (not only or t.get("batch", "") in ("", only))),
                              key=lambda t: t.get("batch", ""))
            for number in block["periods"]:
                yield {"section": code, "day": DAYS[block["day"]],
                       **({"batch": only} if only else {}),
                       "start_time": times[number]["start"], "end_time": times[number]["end"],
                       "subject": block["subjectId"],
                       "subject_name": data["subjects"].get(block["subjectId"], {}).get("name"),
                       "room": room, "room_b1": by_batch.get("B1"), "room_b2": by_batch.get("B2"),
                       "faculty": [{"batch": t.get("batch", ""), "faculty_id": t["facultyId"],
                                    "name": data["faculty"].get(t["facultyId"], {}).get("fullName", t["facultyId"])}
                                   for t in teachers]}

    def version(self):
        data = self._published()
        term, version = data["term"], data["version"]
        return {"semester": term["label"],
                "effective_from": version.get("effectiveFrom"),
                "source": ", ".join(version.get("sourceFiles", []))}

    def user(self, email):
        return None  # ponytail: no accounts in the schema yet, so only AUTH_MODE=none works. Add with sign-in.

    def sections(self, programme=None):
        data = self._published()
        return [{"code": code, "programme": s["programme"],
                 "cycle": (s.get("cycle") or "").capitalize(),
                 "class_advisor": data["faculty"].get(s.get("classAdvisorId"), {}).get("fullName")}
                for code, s in sorted(data["sections"].items())
                if programme is None or s["programme"].upper() == programme.upper()]

    @staticmethod
    def _copy(slots):
        """Callers edit slots, so never hand out the cached ones."""
        return [{**s, "faculty": [dict(f) for f in s["faculty"]]} for s in slots]

    def section_slots(self, section, day=None):
        return self._copy(s for s in self._published()["slots"]
                          if s["section"] == section.upper() and day in (None, s["day"]))

    def faculty_slots(self, faculty_id, day=None):
        return self._copy(s for s in self._published()["slots"] if day in (None, s["day"])
                          and any(f["faculty_id"] == faculty_id for f in s["faculty"]))

    def find_faculty(self, text):
        words = [faculty_key(w) for w in text.replace(".", " ").split() if faculty_key(w)]
        if not words:
            return []
        data = self._published()
        people = sorted(((i, f["fullName"], [faculty_key(n) for n in [f["fullName"], *f.get("aliases", [])]])
                         for i, f in data["faculty"].items()),
                        key=lambda p: p[1])
        found = ([p for p in people if faculty_key(text) in p[2]]
                 or [p for p in people if any(all(w in key for w in words) for key in p[2])])
        return [{"faculty_id": i, "name": name} for i, name, _ in found]

    def sections_taught(self, faculty_id):
        return {s["section"] for s in self.faculty_slots(faculty_id)}
