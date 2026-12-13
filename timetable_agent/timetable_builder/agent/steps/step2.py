"""Step 2: the period and break times of the chosen year."""
import re

from timetable_builder.agent.panel import reply, show
from timetable_builder.agent.state import data_of, save_all
from timetable_builder.agent.steps.common import break_names, chosen_sections, year_has_times
from timetable_builder.agent.steps.start import check_screen, copying, keep
from timetable_builder.agent.steps.step1 import step1_screen
from timetable_builder.engine.data import combine_inputs
from timetable_builder.ui import screens


def _year_times(state, year):
    """(days, [(start, end)]) the session has for this year of study, else the university's standard times."""
    from timetable_builder.engine.data import setup
    from timetable_builder.engine.scheduling.week import norm_time
    rows = [r for r in data_of(state).get("time_grid") or [] if str(r.get("year") or "") == str(year)] or setup.standard_time_grid(year)
    periods = sorted((norm_time(r["start"]), norm_time(r["end"])) for r in rows)
    days = "Mon-Sat" if "sat" in str(rows[0].get("working_days") or "").lower() else "Mon-Fri"
    return days, periods


def step2_reply(state, name, context):
    """Step 2: the time slots of the scope's year, handled by the program (no AI)."""
    scope = state.get("scope") or {}
    if not scope.get("year") or not chosen_sections(state):
        return reply("Step 1 comes first: choose the academic details and sections.", step1_screen(state))
    year = scope["year"]
    if name == "step2_start" and copying(state) and year_has_times(state, year):
        keep(state, 1)
        return check_screen(state, 2)
    if name in ("step2_start", "step2_change"):
        state["step"] = 2
        days, periods = _year_times(state, year)
        names = break_names(state, year)
        return reply(f"**Step 2:** check the period and break times for year {year} beside the chat. They are filled in with "
                      "the university's usual times — change any box, then press **Next**.",
                      show(state, lambda sid: screens.times_form(sid, year, periods, days, names=names)))
    days, periods, names, problems = screens.read_times(context)
    if problems:
        note = "Please fix: " + "; ".join(problems) + "."
        typed = {k: context.get(k) for k in context if re.fullmatch(r"[sebn]\d+", k)}
        return reply(note, show(state, lambda sid: screens.times_form(sid, year, periods, days or "Mon-Fri", note, typed)))
    state["break_names"] = {**(state.get("break_names") or {}), str(year): names}
    others = [r for r in data_of(state).get("time_grid") or [] if str(r.get("year") or "") != str(year)]
    rows = [{"year": year, "working_days": days, "period": f"P{n}", "start": start, "end": end,
             "source": {"file": "step 2", "sheet": None, "row": None}} for n, (start, end) in enumerate(periods, start=1)]
    state["inputs"] = combine_inputs.replace_kinds(state["inputs"], {"time_grid": others + rows}, "step 2")
    save_all(state)
    state["step"] = 2
    return reply(f"✅ Step 2 done: {len(periods)} periods a day, {days.replace('-', '–')}. Press **Next: empty timetable** "
                  "when ready, or **Change** to fix anything.", show(state, lambda sid: screens.times_card(sid, year, days, periods, names)))
