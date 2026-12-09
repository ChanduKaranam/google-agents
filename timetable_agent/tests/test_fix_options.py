import copy

from builder.checker import check
from builder.fix_options import apply_option, auto_fix, suggest
from builder.room_placer import place_rooms
from builder.teacher_report import teacher_report
from builder.theory_placer import place_theory, types_and_limits
from test_room_model import room
from test_theory_placer import GRID, data as base_data, subject, teacher

WEEK = ("Mon", "Tue", "Wed", "Thu", "Fri")


def stage(d, fixed, *keys):
    """Place subjects one group at a time, in the order given, so the test decides who gets in first."""
    for section, name in keys:
        result = place_theory(d, sections=[section], fixed=fixed, only={(section, name)})
        fixed = {**fixed, **result["sections"]}
    return fixed, result["unplaced"]


def blocked(day_periods):
    """A section whose periods are all taken by something else, except the (day, period) pairs listed."""
    return [{"day": day, "periods": [n], "start": r["start"], "end": r["end"], "subjectId": "OTH", "rooms": []}
            for day in WEEK for n, r in enumerate(GRID, start=1) if (day, n) not in day_periods]


def sound(d, tt):
    types, limits = types_and_limits(d)
    flags = [f for t in teacher_report(d, tt)["teachers"] for f in t["flags"]]
    return check(tt, types, limits) == [] and flags == []


# --- a class that needs two periods in a row, with the free periods split by another class -------------------------

def split_case():
    d = base_data(sections=1)
    d["subjects"] = [subject("M", "MAT", 1), subject("E", "ENG", 2, 2)]
    d["faculty"] = [teacher("T3", ["M"]), teacher("T5", ["E"])]
    fixed = {"1CSE01": {"classes": blocked({("Mon", 1), ("Mon", 2), ("Mon", 3)}), "teaching": []}}
    tt, _ = stage(d, fixed, ("1CSE01", "MAT"))
    tt, unplaced = stage(d, tt, ("1CSE01", "ENG"))
    return d, tt, unplaced


def test_the_setup_really_leaves_the_two_period_class_unplaced():
    d, tt, unplaced = split_case()
    assert [(u["subject"], u["reason_code"]) for u in unplaced] == [("ENG", "no_time")]


def test_moving_one_class_frees_the_block_and_fixes_itself_when_nothing_is_approved():
    d, tt, unplaced = split_case()
    result = suggest(d, tt, unplaced)
    [fix] = result["fixes"]
    first = fix["options"][0]
    assert first["kind"] == "move" and first["asks_first"] is False and first["classes_changed"] >= 2
    assert "MAT" in first["summary"] and "ENG" in first["summary"]
    done = apply_option(result, first["id"])
    assert done["ok"] is True and sound(d, done["timetable"])
    assert {c["subjectId"] for c in done["timetable"]["1CSE01"]["classes"]} >= {"MAT", "ENG"}


def test_moving_a_class_of_an_approved_section_asks_first():
    d, tt, unplaced = split_case()
    option = suggest(d, tt, unplaced, approved=["1CSE01"])["fixes"][0]["options"][0]
    assert option["asks_first"] is True and "approved" in option["why_ask"]


def test_the_input_is_never_changed():
    d, tt, unplaced = split_case()
    before = (copy.deepcopy(d), copy.deepcopy(tt), copy.deepcopy(unplaced))
    result = suggest(d, tt, unplaced)
    apply_option(result, result["fixes"][0]["options"][0]["id"])
    assert (d, tt, unplaced) == before


# --- a teacher at the weekly limit ---------------------------------------------------------------------------------

def limit_case():
    d = base_data(sections=3)
    d["subjects"] = [subject("P", "PHY", 4), subject("M", "MAT", 4)]
    d["faculty"] = [teacher("T1", ["P", "M"], hours=8), teacher("T4", ["M"], hours=4)]
    tt, _ = stage(d, {}, ("1CSE03", "MAT"), ("1CSE01", "PHY"))
    tt, unplaced = stage(d, tt, ("1CSE02", "PHY"))
    return d, tt, unplaced


def test_the_limit_case_is_unplaced_for_the_teachers_hours():
    d, tt, unplaced = limit_case()
    assert [(u["section"], u["subject"], u["reason_code"]) for u in unplaced] == [("1CSE02", "PHY", "teacher_limit")]


def test_giving_another_teacher_a_class_frees_hours_and_asks_first():
    d, tt, unplaced = limit_case()
    options = suggest(d, tt, unplaced)["fixes"][0]["options"]
    swap = next(o for o in options if o["kind"] == "swap_teacher")
    assert swap["asks_first"] is True and "teacher" in swap["why_ask"] and "T4" in swap["summary"]
    done = apply_option(suggest(d, tt, unplaced), swap["id"])
    assert done["ok"] and sound(d, done["timetable"])
    assert {t["facultyId"] for t in done["timetable"]["1CSE03"]["teaching"]} == {"T4"}


def test_raising_a_limit_is_offered_with_an_exact_number_and_asks_first():
    d, tt, unplaced = limit_case()
    raise_ = next(o for o in suggest(d, tt, unplaced)["fixes"][0]["options"] if o["kind"] == "raise_limit")
    assert raise_["asks_first"] is True and raise_["raise"] == {"teacher": "T1", "limit": "theory_hours", "from": 8, "to": 12}
    done = apply_option(suggest(d, tt, unplaced), raise_["id"])
    assert done["ok"] and done["data"]["faculty"][0]["theory_hours"] == 12 and d["faculty"][0]["theory_hours"] == 8


# --- the case in the ticket: a teacher at the daily limit and the others busy ---------------------------------------------

def daily_case():
    d = base_data(sections=3)
    d["subjects"] = [subject("P", "PHY", 5)]
    d["faculty"] = [teacher("T1", ["P"], hours=20, per_day=1), teacher("T2", ["P"], hours=20, per_day=1)]
    tt, _ = stage(d, {}, ("1CSE01", "PHY"), ("1CSE02", "PHY"))
    tt, unplaced = stage(d, tt, ("1CSE03", "PHY"))
    return d, tt, unplaced


def test_a_teacher_at_the_daily_limit_with_the_others_busy_gets_valid_options():
    d, tt, unplaced = daily_case()
    assert [u["reason_code"] for u in unplaced] and unplaced[0]["reason_code"] in ("teacher_day", "teacher_busy")
    result = suggest(d, tt, unplaced)
    options = result["fixes"][0]["options"]
    assert options and all(o["kind"] in ("raise_limit", "move", "swap_teacher") for o in options)
    for option in options:
        done = apply_option(result, option["id"])
        assert done["ok"] is True and sound(done["data"], done["timetable"]), option
    assert any(o["raise"]["limit"] == "max_hours_per_day" and o["raise"]["to"] == 2 for o in options if o["kind"] == "raise_limit")


def test_an_option_that_breaks_a_rule_is_never_returned():
    d, tt, unplaced = daily_case()
    result = suggest(d, tt, unplaced)
    for option in result["fixes"][0]["options"]:
        after = apply_option(result, option["id"])
        if option["kind"] != "raise_limit":
            assert sound(d, after["timetable"])


# --- ranking and limits on how many are shown -------------------------------------------------------------------------

def test_options_that_do_not_ask_come_before_options_that_do():
    d, tt, unplaced = limit_case()
    asks = [o["asks_first"] for o in suggest(d, tt, unplaced)["fixes"][0]["options"]]
    assert asks == sorted(asks)


def test_at_most_three_options_are_shown_for_each_problem_and_ids_are_unique():
    d, tt, unplaced = daily_case()
    result = suggest(d, tt, unplaced)
    ids = [o["id"] for fix in result["fixes"] for o in fix["options"]]
    assert len(result["fixes"][0]["options"]) <= 3 and len(ids) == len(set(ids))
    assert len(suggest(d, tt, unplaced, max_options=1)["fixes"][0]["options"]) == 1


# --- when nothing works, say what is needed ---------------------------------------------------------------------------

def test_a_subject_nobody_is_listed_for_says_a_teacher_is_needed():
    d = base_data(sections=1)
    d["subjects"] = [subject("P", "PHY", 4)]
    d["faculty"] = []
    result = place_theory(d)
    [fix] = suggest(d, result["sections"], result["unplaced"])["fixes"]
    assert fix["options"] == [] and "teacher" in fix["needs"] and "4" in fix["needs"]


def test_a_section_with_more_periods_than_it_has_says_so():
    d = base_data(sections=1)
    d["subjects"] = [subject("P", "PHY", 31)]
    d["faculty"] = [teacher("T1", ["P"], hours=40, per_day=8)]
    result = place_theory(d)
    [fix] = suggest(d, result["sections"], result["unplaced"])["fixes"]
    assert fix["options"] == [] and "31" in fix["needs"]


def test_when_no_single_teacher_has_the_hours_the_needs_say_how_many_are_short():
    d = base_data(sections=2)
    d["subjects"] = [subject("P", "PHY", 4)]
    d["faculty"] = [teacher("T1", ["P"], hours=6)]
    tt = place_theory(d)
    unplaced = [u for u in tt["unplaced"] if u["reason_code"] == "teacher_limit"]
    [fix] = suggest(d, tt["sections"], unplaced)["fixes"]
    assert any(o["kind"] == "raise_limit" for o in fix["options"]) and fix["options"][0]["raise"]["to"] == 8


def test_unplaced_labs_are_explained_but_not_moved():
    d = base_data(sections=1)
    lab = {"section": "1CSE01", "subject": "PHYL", "batch": "B1", "session": 1, "reason_code": "no_room", "reason": "no suitable lab room is free in any block"}
    [fix] = suggest(d, {"1CSE01": {"classes": [], "teaching": []}}, [lab])["fixes"]
    assert fix["options"] == [] and "lab" in fix["needs"]


# --- rooms ------------------------------------------------------------------------------------------------------------

def room_case():
    d = base_data(sections=2)
    d["rooms"] = [room("A1")]
    tt = place_theory(d)["sections"]
    placed = place_rooms(d, tt)
    return d, placed["sections"], placed["unplaced"]


def test_a_class_with_no_room_can_move_to_a_time_when_a_room_is_free():
    d, tt, unplaced = room_case()
    assert unplaced
    result = suggest(d, tt, unplaced[:1])
    options = result["fixes"][0]["options"]
    assert options and options[0]["kind"] == "move_class" and options[0]["asks_first"] is False
    done = apply_option(result, options[0]["id"])
    assert done["ok"] is True
    item = unplaced[0]
    def roomless(timetable):
        return [(code, c["day"], c["start"]) for code, s in timetable.items() for c in s["classes"] if c["subjectId"] != "LIB" and not c["rooms"]]
    assert (item["section"], item["day"], item["start"]) not in roomless(done["timetable"]) or \
        not [c for c in done["timetable"][item["section"]]["classes"] if (c["subjectId"], c["day"], c["start"]) == (item["subject"], item["day"], item["start"])]
    assert len(roomless(done["timetable"])) == len(roomless(tt)) - 1


def test_a_room_fix_in_an_approved_section_asks_first():
    d, tt, unplaced = room_case()
    option = suggest(d, tt, unplaced[:1], approved=[unplaced[0]["section"]])["fixes"][0]["options"][0]
    assert option["asks_first"] is True


# --- fixing by itself while building ----------------------------------------------------------------------------------

def test_auto_fix_applies_only_fixes_that_ask_nothing():
    d, tt, unplaced = split_case()
    done = auto_fix(d, tt, unplaced)
    assert done["left"] == [] and len(done["fixed"]) == 1 and sound(d, done["timetable"])
    d2, tt2, unplaced2 = split_case()
    held = auto_fix(d2, tt2, unplaced2, approved=["1CSE01"])
    assert [u["subject"] for u in held["left"]] == ["ENG"] and held["timetable"] == tt2


def test_auto_fix_never_changes_a_teacher_or_a_limit():
    d, tt, unplaced = limit_case()
    done = auto_fix(d, tt, unplaced)
    assert [u["subject"] for u in done["left"]] == ["PHY"] and done["data"] == d and done["timetable"] == tt


# --- checks the candidates cannot get around ----------------------------------------------------------------------------

def test_a_candidate_that_breaks_a_rule_is_dropped_even_if_a_generator_offers_it(monkeypatch):
    import builder.fix_options as fo
    d, tt, unplaced = split_case()
    bad = copy.deepcopy(tt)
    bad["1CSE01"]["classes"].append(dict(bad["1CSE01"]["classes"][0]))  # the same class twice: the section is in two places
    monkeypatch.setattr(fo, "move_candidates", lambda *a: [bad])
    monkeypatch.setattr(fo, "raise_candidates", lambda *a: [])
    [fix] = fo.suggest(d, tt, unplaced)["fixes"]
    assert fix["options"] == [] and fix["needs"]


def test_a_fix_that_asks_no_question_ranks_above_a_smaller_one_that_does(monkeypatch):
    import builder.fix_options as fo
    d, tt, unplaced = split_case()
    move = suggest(d, tt, unplaced)["after"]["1.1"][1]
    smaller = copy.deepcopy(move)
    smaller["1CSE01"]["classes"] = [c for c in smaller["1CSE01"]["classes"] if c["subjectId"] != "MAT"]
    raise_ = {"teacher": "T5", "limit": "theory_hours", "from": 20, "to": 21}
    monkeypatch.setattr(fo, "move_candidates", lambda *a: [move])
    monkeypatch.setattr(fo, "raise_candidates", lambda *a: [(raise_, d, smaller)])
    options = fo.suggest(d, tt, unplaced)["fixes"][0]["options"]
    assert [o["kind"] for o in options] == ["move", "raise_limit"] and options[0]["classes_changed"] > options[1]["classes_changed"]


def test_a_move_and_a_teacher_swap_are_both_offered_when_both_work():
    d, tt, unplaced = split_case()
    d["faculty"].append(teacher("T6", ["M"]))
    options = suggest(d, tt, unplaced)["fixes"][0]["options"]
    assert [o["kind"] for o in options][:2] == ["move", "swap_teacher"] and options[0]["asks_first"] is False and options[1]["asks_first"] is True


def test_a_limit_the_data_does_not_give_is_never_raised():
    d, tt, unplaced = limit_case()
    d["faculty"][0]["max_hours_per_day"] = None
    options = suggest(d, tt, unplaced)["fixes"][0]["options"]
    assert options and all(o["raise"]["limit"] == "theory_hours" for o in options if o["kind"] == "raise_limit")
