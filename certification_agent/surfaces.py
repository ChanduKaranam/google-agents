"""A2UI v0.8 cards for the certification agent.

A tool records what to draw in `state["surface"]` as {"kind", "data"}; `render`
turns that into A2UI messages. v0.8 has no Table and no ProgressBar, so lists are
columns of Text and progress is "3 of 5 courses".

The quiz card reads the attempt from the store and never includes the answer
key or explanations; those appear only on the result card after submission.
"""

from .a2ui import button, card, column, row, surface, text

CHECK, OPEN = "✓", "○"


def _card(prefix: str, components: list[dict], child_ids: list[str]) -> list[dict]:
    components.append(column(f"{prefix}-main-column", child_ids))
    components.append(card(f"{prefix}-card", f"{prefix}-main-column"))
    return surface(prefix, components, f"{prefix}-card")


def _lines(prefix: str, lines: list[tuple[str, str]]) -> tuple[list[dict], list[str]]:
    """(hint, text) pairs into Text components with stable ids."""
    components, ids = [], []
    for index, (hint, content) in enumerate(lines):
        component_id = f"{prefix}-line{index}"
        components.append(text(component_id, content, hint))
        ids.append(component_id)
    return components, ids


def _progress(data: dict, store) -> list[dict]:
    lines = []
    if data.get("email"):
        lines.append(("h3", data["email"]))
    for cert in data["certifications"]:
        lines.append(("h3", cert["path_name"]))
        summary = f"{cert['done']} of {cert['total']} courses"
        if cert.get("as_of"):
            summary += f" · as of {cert['as_of']}"
        if cert.get("stale"):
            summary += " · data may be out of date"
        lines.append(("body", summary))
        for course in cert["courses"]:
            mark = CHECK if course["done"] else OPEN
            earned = f" — earned by {course['earned_by']}" if course["earned_by"] else ""
            lines.append(("body", f"{mark} {course['name']}{earned}"))
    components, ids = _lines("progress", lines)
    return _card("progress", components, ids)


def _certifications(data: dict, store) -> list[dict]:
    lines = []
    for path in data["paths"]:
        lines.append(("h3", f"{path['name']} ({path['id']})"))
        lines += [("body", f"{c['name']} — course {c['id']}") for c in path["courses"]]
    if not lines:
        lines = [("body", "No certifications are tracked yet.")]
    components, ids = _lines("certs", lines)
    return _card("certs", components, ids)


def _cohort(data: dict, store) -> list[dict]:
    counts = data["counts"]
    scope = f" · section {data['section']}" if data.get("section") else ""
    lines = [("h3", data["path"]["name"] + scope),
             ("body", f"{data['students']} students"),
             ("body", f"{CHECK} Complete: {counts['complete']}"),
             ("body", f"In progress: {counts['in_progress']}"),
             ("body", f"Not started: {counts['not_started']}"),
             ("body", f"No data yet: {counts['no_profile']}")]
    if data.get("stale"):
        lines.append(("caption", f"{data['stale']} rows are over 4 days old."))
    components, ids = _lines("cohort", lines)
    return _card("cohort", components, ids)


_STATUS_WORDS = {"no_profile": "no data yet", "not_started": "not started",
                 "in_progress": "in progress", "complete": "complete"}


def _behind(data: dict, store) -> list[dict]:
    lines = [("h3", f"Behind on {data['path']['name']}")]
    if not data["students"]:
        lines.append(("body", "Everyone is complete."))
    for s in data["students"]:
        who = s.get("name") or s["email"]
        activity = "" if s["activity"] == "unknown" else f" · {s['activity']}"
        lines.append(("body", f"{who} — {s['done']}/{s['total']},"
                              f" {_STATUS_WORDS[s['status']]}{activity}"))
    if data.get("more"):
        lines.append(("caption", f"…and {data['more']} more."))
    components, ids = _lines("behind", lines)
    return _card("behind", components, ids)


def _quiz(data: dict, store) -> list[dict]:
    prefix = "quiz"
    attempt = store.get_attempt(data["attempt_id"])
    if attempt is None:
        return []
    total = len(attempt["question_ids"])
    pending = [qid for qid in attempt["question_ids"] if qid not in attempt["answers"]]
    components, ids = [], []
    if attempt.get("submitted_at"):
        components.append(text(f"{prefix}-done", "This quiz is already submitted."))
        return _card(prefix, components, [f"{prefix}-done"])
    if not pending:
        components.append(text(f"{prefix}-all", f"All {total} questions answered."))
        components.append(text(f"{prefix}-submit-label", "Submit for grading"))
        components.append(button(f"{prefix}-submit", f"{prefix}-submit-label",
                                 "quiz_submit", {"attempt_id": attempt["id"]}))
        return _card(prefix, components, [f"{prefix}-all", f"{prefix}-submit"])

    question = store.get_question(pending[0])  # only text and options are drawn
    number = total - len(pending) + 1
    components.append(text(f"{prefix}-count", f"Question {number} of {total}", "caption"))
    components.append(text(f"{prefix}-text", question["text"], "h3"))
    ids += [f"{prefix}-count", f"{prefix}-text"]
    for index, option in enumerate(question["options"]):
        label_id, button_id = f"{prefix}-opt{index}-label", f"{prefix}-opt{index}"
        components.append(text(label_id, f"{chr(65 + index)}. {option}"))
        components.append(button(button_id, label_id, "quiz_answer",
                                 {"attempt_id": attempt["id"], "question_id": question["id"],
                                  "choice": index}))
        ids.append(button_id)
    return _card(prefix, components, ids)


def _quiz_result(data: dict, store) -> list[dict]:
    lines = [("h3", f"Score: {data['score']} out of {data['total']}"),
             ("caption", "Graded quiz" if data["mode"] == "graded" else "Practice — not counted")]
    for r in data["review"]:
        mark = CHECK if r["correct"] else "✗"
        right = r["options"][r["answer"]]
        lines.append(("body", f"{mark} {r['text']}"))
        lines.append(("caption", f"Answer: {right}. {r['explanation']}".strip()))
    components, ids = _lines("result", lines)
    return _card("result", components, ids)


_RENDERERS = {"my_progress": _progress, "certifications": _certifications,
              "cohort": _cohort, "behind": _behind, "quiz": _quiz,
              "quiz_result": _quiz_result}


def render(picked: dict, store) -> list[dict]:
    renderer = _RENDERERS.get(picked.get("kind"))
    return renderer(picked["data"], store) if renderer else []


# --- follow-up chips ------------------------------------------------------------

_CHIPS = {
    "student": [("My progress", "show", {"view": "my_progress"}),
                ("Practice quiz", "show", {"view": "practice_picker"}),
                ("Certifications", "show", {"view": "certifications"})],
    "faculty": [("Cohort overview", "show", {"view": "cohort"}),
                ("Who is behind?", "show", {"view": "behind"}),
                ("Certifications", "show", {"view": "certifications"})],
}


def chip_labels(role: str | None) -> list[tuple[str, str, dict]]:
    return _CHIPS.get(role or "", [])


def chips(entries: list[tuple[str, str, dict]]) -> list[dict]:
    """A row of buttons drawn after every reply: GE gives an agent no menu of its own."""
    if not entries:
        return []
    prefix = "chips"
    components, ids = [], []
    for index, (label, name, context) in enumerate(entries):
        label_id, button_id = f"{prefix}-c{index}-label", f"{prefix}-c{index}"
        components.append(text(label_id, label))
        components.append(button(button_id, label_id, name, context))
        ids.append(button_id)
    components.append(row(f"{prefix}-row", ids))
    components.append(column(f"{prefix}-main-column", [f"{prefix}-row"]))
    return surface(prefix, components, f"{prefix}-main-column")


def practice_picker(paths: list[dict]) -> list[dict]:
    """One button per course, starting a practice quiz on it."""
    prefix = "pick"
    components, ids = [text(f"{prefix}-title", "Pick a course to practise", "h3")], [f"{prefix}-title"]
    for path in paths:
        for course in path["courses"]:
            label_id, button_id = f"{prefix}-{course['id']}-label", f"{prefix}-{course['id']}"
            if button_id in ids:
                continue  # a course shared by two paths gets one button
            components.append(text(label_id, course["name"]))
            components.append(button(button_id, label_id, "start_practice",
                                     {"course_id": course["id"]}))
            ids.append(button_id)
    return _card(prefix, components, ids)
