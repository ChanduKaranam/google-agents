"""Role rules and answers. No SQL here, so it works with any repository."""
from .config import Settings
from .repository.base import TimetableRepository

DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday"]


class Denied(Exception):
    pass


class BadRequest(Exception):
    pass


def normal_batch(batch):
    if not batch:
        return None
    value = batch.replace(" ", "").upper()
    if value not in ("B1", "B2"):
        raise BadRequest("Lab batch must be B1 or B2.")
    return value


GUEST = {"role": "guest", "section": None, "batch": None, "faculty_id": None, "faculty_name": None}
SEES_ALL = ("coordinator", "guest")
# Signed in but not on the roster: may look up any section, never a faculty timetable.
UNREGISTERED = {"role": "unregistered", "section": None, "batch": None, "faculty_id": None, "faculty_name": None}


def normal_day(day):
    if not day:
        return None
    matches = [d for d in DAYS if len(day.strip()) >= 3 and d.lower().startswith(day.strip().lower())]
    if not matches:
        raise BadRequest("Day must be Monday to Friday.")
    return matches[0]


class TimetableService:
    def __init__(self, repo: TimetableRepository, settings: Settings):
        self.repo, self.settings = repo, settings

    def user(self, email):
        if self.settings.auth_mode == "none":  # pilot: nobody signs in, so there is nobody to look up
            return GUEST
        if not email:
            raise Denied("This account is not registered for the timetable assistant.")
        return self.repo.user(email) or UNREGISTERED

    def _reply(self, **data):
        v = self.repo.version()
        return {"semester": v["semester"], "effective_from": v["effective_from"], **data}

    def _check_section(self, user, section):
        if user["role"] in SEES_ALL or user["role"] == "unregistered":
            return
        if user["role"] == "student":
            if self.settings.student_scope == "all" or section == user["section"]:
                return
            raise Denied(f"Students can only view their own section ({user['section']}).")
        if self.settings.faculty_scope == "all" or section in self.repo.sections_taught(user["faculty_id"]):
            return
        raise Denied("Faculty can only view sections they teach.")

    def _check_faculty(self, user, faculty_id):
        if user["role"] in SEES_ALL or (user["role"] == "faculty" and user["faculty_id"] == faculty_id):
            return
        scope = self.settings.student_scope if user["role"] == "student" else self.settings.faculty_scope
        if scope != "all":
            raise Denied("You are not allowed to view this faculty member's timetable.")

    def _section(self, code):
        code = (code or "").replace(" ", "").replace("-", "").upper()
        if not any(s["code"] == code for s in self.repo.sections()):
            raise BadRequest(f"No section '{code}' in the published timetable. Example: 1CSE01.")
        return code

    @staticmethod
    def _for_batch(slots, batch):
        """Keep only one batch's faculty and room on lab slots."""
        if not batch:
            return slots
        out = []
        for s in slots:
            s = dict(s)
            if s["room_b1"] or s["room_b2"]:
                s["room"] = s["room_b1"] if batch == "B1" else s["room_b2"]
                s["room_b1"] = s["room_b2"] = None
            s["faculty"] = [f for f in s["faculty"] if f["batch"] in ("", batch)]
            out.append(s)
        return out

    @staticmethod
    def _public(slots):
        return [{**{k: v for k, v in s.items() if v not in (None, "") and k != "faculty"},
                 "faculty": [{"name": f["name"], **({"batch": f["batch"]} if f["batch"] else {})}
                             for f in s["faculty"]]} for s in slots]

    def whoami(self, email):
        u = self.user(email)
        return self._reply(role=u["role"], section=u["section"], batch=u["batch"], faculty_name=u["faculty_name"])

    def my_timetable(self, email, day=None):
        u, day = self.user(email), normal_day(day)
        if u["role"] == "student" and u["section"]:
            slots = self._for_batch(self.repo.section_slots(u["section"], day), u["batch"])
            return self._reply(section=u["section"], batch=u["batch"], classes=self._public(slots))
        if u["role"] == "faculty" and u["faculty_id"]:
            return self._reply(faculty=u["faculty_name"], classes=self._public(self._taught(u["faculty_id"], day)),
                               note="First-year classes only.")
        if u["role"] == "unregistered":
            raise BadRequest("This account is not registered yet. Ask the user for their section and lab batch "
                             "(B1 or B2), then use get_section_timetable.")
        if u["role"] == "guest":
            raise BadRequest("There is no sign-in. Ask the user for their section and lab batch (B1 or B2), "
                             "then use get_section_timetable. For faculty, ask their faculty name and use "
                             "get_faculty_timetable.")
        raise BadRequest("This account has no personal timetable. Ask for a section or faculty member.")

    def _taught(self, faculty_id, day):
        out = []
        for s in self.repo.faculty_slots(faculty_id, day):
            batches = {f["batch"] for f in s["faculty"] if f["faculty_id"] == faculty_id}
            batch = batches.pop() if len(batches) == 1 else ""
            out += self._for_batch([s], batch)
        return out

    def section_timetable(self, email, section, day=None, batch=None):
        u, code, day, batch = self.user(email), self._section(section), normal_day(day), normal_batch(batch)
        self._check_section(u, code)
        slots = self._for_batch(self.repo.section_slots(code, day), batch)
        return self._reply(section=code, **({"batch": batch} if batch else {}), classes=self._public(slots))

    def faculty_timetable(self, email, faculty_name, day=None):
        u, day = self.user(email), normal_day(day)
        if u["role"] == "unregistered":
            raise Denied("Faculty timetables are only for registered accounts.")
        scope = self.settings.student_scope if u["role"] == "student" else self.settings.faculty_scope
        limited = u["role"] not in SEES_ALL and scope != "all"
        if limited and u["role"] == "student":
            raise Denied("You are not allowed to view faculty timetables.")
        matches = self.repo.find_faculty(faculty_name)
        if limited:
            # Never list other people's names to someone who may only see their own.
            matches = [m for m in matches if m["faculty_id"] == u["faculty_id"]]
            if not matches:
                raise Denied("You can only view your own faculty timetable.")
        if not matches:
            raise BadRequest(f"No faculty member matches '{faculty_name}'.")
        if len(matches) > 1:
            return self._reply(ambiguous=True, matches=[m["name"] for m in matches[:10]],
                               ask="Which faculty member do you mean?")
        self._check_faculty(u, matches[0]["faculty_id"])
        return self._reply(faculty=matches[0]["name"],
                           classes=self._public(self._taught(matches[0]["faculty_id"], day)),
                           note="First-year classes only. Does not show whether this person is free.")

    def class_details(self, email, subject, section=None, batch=None):
        u, batch = self.user(email), normal_batch(batch)
        section = section or u["section"]
        if not section:
            raise BadRequest("Which section?")
        code = self._section(section)
        self._check_section(u, code)
        wanted = subject.strip().lower()
        slots = self.repo.section_slots(code)
        exact = [s for s in slots if s["subject"].lower() == wanted]
        found = exact or [s for s in slots if wanted and wanted in (s["subject_name"] or "").lower()]
        if not found:
            raise BadRequest(f"{code} has no subject matching '{subject}'. "
                             f"Subjects: {', '.join(sorted({s['subject'] for s in slots}))}")
        if not batch and u["role"] == "student" and code == u["section"]:
            batch = u["batch"]
        found = self._for_batch(found, batch)
        return self._reply(section=code, classes=self._public(found))

    def sections(self, email, programme=None):
        self.user(email)
        return self._reply(sections=[{k: s[k] for k in ("code", "programme", "cycle")}
                                     for s in self.repo.sections(programme)])
