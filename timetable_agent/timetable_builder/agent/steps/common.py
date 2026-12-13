"""Helpers every step uses: the chosen sections, the scope, break names, each section's week, the rooms."""
from timetable_builder.agent.state import data_of


def chosen_sections(state):
    branches = (state.get("scope") or {}).get("branches") or []
    return [r for r in data_of(state).get("sections") or [] if r.get("programme") in branches]


def flow_scope(state):
    scope = state["scope"]
    return {**scope, "branches": scope.get("branches") or sorted({r.get("programme") for r in chosen_sections(state) if r.get("programme")})}


def break_names(state, year):
    """{break start: name} the coordinator gave for this year in step 2 (empty: Lunch / Tea break by length)."""
    return dict((state.get("break_names") or {}).get(str(year)) or {})


def year_has_times(state, year):
    return any(str(r.get("year") or "") == str(year) for r in data_of(state).get("time_grid") or [])


def section_weeks(state, timetable=None):
    """Each step 1 section's week (grid_view.section_grid) with whatever the session has placed so far."""
    from timetable_builder.engine.reports.grid_view import section_grid
    data = data_of(state)
    names = break_names(state, (state.get("scope") or {}).get("year"))
    teachers = {str(f.get("faculty_id")): str(f.get("name") or "").strip() for f in data.get("faculty") or []}  # shown in cells
    return [{**section_grid(data, timetable if timetable is not None else state.get("flow_timetable") or {}, r["section"]),
             "break_names": names, "teacher_names": teachers} for r in chosen_sections(state)]


def classrooms_of(state):
    from timetable_builder.engine.scheduling.room_model import classrooms
    return classrooms(data_of(state))


def room_rows(state):
    return [r for r in data_of(state).get("rooms") or []]


def sections_text(names):
    """Section names for a message, with runs shortened: ["1CSE01", "1CSE02", "1CSE03", "1ECE05"] -> "1CSE01–1CSE03 and
    1ECE05". Every section is named, so the coordinator knows exactly where a change is needed."""
    import re
    runs = []  # [prefix, first number, last number, width, first name, last name]
    for name in sorted(set(names), key=lambda n: (re.sub(r"\d+$", "", n), int(re.search(r"(\d+)$", n)[1]) if re.search(r"\d+$", n) else -1)):
        match = re.fullmatch(r"(.*?)(\d+)", name)
        if match and runs and runs[-1][0] == match[1] and runs[-1][2] + 1 == int(match[2]):
            runs[-1][2], runs[-1][5] = int(match[2]), name
        elif match:
            runs.append([match[1], int(match[2]), int(match[2]), len(match[2]), name, name])
        else:
            runs.append([name, None, None, 0, name, name])
    parts = [r[4] if r[4] == r[5] else (f"{r[4]}, {r[5]}" if r[2] - r[1] == 1 else f"{r[4]}–{r[5]}") for r in runs]
    return parts[0] if len(parts) == 1 else ", ".join(parts[:-1]) + " and " + parts[-1] if parts else ""


def subject_groups(sections, subjects):
    """(subjects in order, {id(subject): who takes it}, [line per group of sections]) when sections of one branch take different
    subjects (the first-year cycles): those every section takes first, then each group's own. The last two are empty when every
    section takes all of its branch's subjects."""
    if not any(r.get("skips") for r in sections):
        return list(subjects), {}, []
    label = lambda s: str(s.get("name") or s.get("short_name") or "").casefold()  # noqa: E731
    skips = {r["section"]: frozenset(str(n).casefold() for n in r.get("skips") or []) for r in sections}
    of_branch, cycles = {}, {}
    for r in sections:
        of_branch.setdefault(str(r.get("programme")).casefold(), []).append(r["section"])
        cycles.setdefault((str(r.get("programme")).casefold(), str(r.get("cycle") or "").strip().casefold()), []).append(r["section"])

    def who(branch, names):
        cycle = next((c for (b, c), theirs in cycles.items() if b == branch and c and theirs == names), "")
        return (f"{cycle.capitalize()} cycle: " if cycle else "") + sections_text(names)

    taken, order = {}, {}
    for place, s in enumerate(subjects):
        branch = str(s.get("programme")).casefold()
        every = of_branch.get(branch, [])
        names = [n for n in every if label(s) not in skips[n]]
        everyone = names == every
        taken[id(s)] = ("All sections" if len(of_branch) == 1 else f"All {s.get('programme')} sections") if everyone else who(branch, names) if names else "No section"
        order[id(s)] = (list(of_branch).index(branch) if branch in of_branch else len(of_branch), 0 if everyone else 1,
                        every.index(names[0]) if names and not everyone else 0, taken[id(s)], place)
    lines = []
    for branch, every in of_branch.items():
        alike = {}
        for n in every:
            alike.setdefault(skips[n], []).append(n)
        mine = [s for s in subjects if str(s.get("programme")).casefold() == branch]
        if len(alike) > 1:
            for left, names in alike.items():
                n = sum(label(s) not in left for s in mine)
                lines.append(f"{who(branch, names)} · {n} subject{'s' if n != 1 else ''}")
    return sorted(subjects, key=lambda s: order[id(s)]), taken, lines


def carry_skips(sections, subjects, renamed=(), added=()):
    """The section rows after a subjects change: `renamed` [(branch, old name, new name)] keep their groups, and an `added` subject
    with a cycle of its own ("Physics") is left out of the sections of another cycle."""
    made = []
    for r in sections:
        branch, cycle = str(r.get("programme")).casefold(), str(r.get("cycle") or "").strip().casefold()
        new = {old.casefold(): name for b, old, name in renamed if b.casefold() == branch}
        skips = [new.get(str(n).casefold(), n) for n in r.get("skips") or []]
        for s in added:
            theirs = str(s.get("cycle") or "").strip().casefold()
            if str(s.get("programme")).casefold() == branch and theirs and cycle and theirs != cycle:
                skips.append(str(s.get("name") or s.get("short_name")))
        there = {str(s.get("name") or s.get("short_name") or "").casefold() for s in subjects if str(s.get("programme")).casefold() == branch}
        skips = [n for n in dict.fromkeys(skips) if str(n).casefold() in there]
        made.append({**{k: v for k, v in r.items() if k != "skips"}, **({"skips": skips} if skips else {})})
    return made


def after_lunch_line(state, timetable, why=""):
    """["🧪 Labs after lunch: 18 of 35. ..."], or [] when there are no labs (or no lunch break). `why`: said when some are not."""
    from timetable_builder.engine.scheduling.rules import labs_after_lunch
    done, total = labs_after_lunch(data_of(state).get("time_grid"), chosen_sections(state), timetable)
    return [f"🧪 Labs after lunch: {done} of {total}." + (f" {why}" if why and done < total else "")] if total else []
