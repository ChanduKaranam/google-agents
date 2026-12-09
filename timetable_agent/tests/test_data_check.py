from builder.data_check import check


def teacher(fid, name, department="Mathematics", **more):
    return {"faculty_id": fid, "name": name, "department": department, "designation": "Professor",
            "theory_subjects": ["MAT101"], "lab_subjects": ["MAT101"], "theory_hours": 9, "lab_hours": 6, **more}


def subject(code="MAT101", kind="theory", **more):
    return {"programme": "CSE", "semester": 1, "subject_code": code, "short_name": code, "name": code, "type": kind,
            "periods_per_week": 3, "block_periods": 1, **more}


def good():
    return {
        "faculty": [teacher("T001", "Dr. A. Example"), teacher("T002", "Ms. B. Sample", "Physics", theory_subjects=["PHY101"], lab_subjects=[])],
        "subjects": [subject(), subject(kind="lab"), subject("PHY101")],
        "sections": [{"section": "1CSE01", "programme": "CSE", "year": 1, "semester": 1, "students": 60, "lab_batches": 2}],
        "rooms": [{"room": "A101", "type": "class", "department": "CSE", "seats": 60},
                  {"room": "LAB1", "type": "lab", "department": "CSE", "seats": 30}],
        "labs": [{"lab_name": "Maths lab", "short_name": "MATL", "programme": "CSE", "rooms": ["LAB1"], "batch_limit": 30}],
    }


def found(data, name):
    return [d for d in check(data) if d["check"] == name]


def test_clean_data_has_no_doubts():
    assert check(good()) == []


def test_every_doubt_says_what_where_how_serious_and_how_to_answer():
    data = good()
    data["faculty"][0]["theory_subjects"] = ["XYZ999"]
    doubt = check(data)[0]
    assert {"id", "check", "severity", "topic", "sheet", "rows", "question", "accepts"} <= set(doubt)
    assert doubt["severity"] in ("blocks", "ask", "info") and doubt["rows"] and doubt["question"].endswith("?")


def test_ids_stay_the_same_when_rows_move():
    data = good()
    data["faculty"][0]["theory_subjects"] = ["XYZ999"]
    before = check(data)[0]["id"]
    data["faculty"].reverse()
    assert check(data)[0]["id"] == before


# --- blanks and bad values from the row verifier, grouped by column ---

def test_a_blank_in_many_rows_is_one_doubt_for_the_column():
    data = good()
    for row in data["subjects"]:
        del row["block_periods"]
    [doubt] = found(data, "blank_column")
    assert (doubt["sheet"], doubt["key"], doubt["rows"], doubt["severity"]) == ("subjects", "block_periods", [1, 2, 3], "blocks")
    assert "3 subjects" in doubt["question"] and "block_periods" in doubt["question"] and "fill_column" in doubt["accepts"]


def test_a_value_that_is_not_a_number_is_one_doubt_for_the_column():
    data = good()
    data["faculty"][0]["lab_hours"] = "TBD"
    [doubt] = found(data, "bad_number")
    assert (doubt["sheet"], doubt["key"], doubt["rows"]) == ("faculty", "lab_hours", [1]) and "TBD" in doubt["question"]


def test_odd_subject_codes_are_one_doubt_listing_them_with_their_teachers():
    data = good()
    data["faculty"][0]["theory_subjects"] = ["MAT101", "RES"]
    data["faculty"][1]["theory_subjects"] = ["RES"]
    [doubt] = found(data, "odd_code")
    assert doubt["rows"] == [1, 2] and "RES" in doubt["question"] and "2 teachers" in doubt["question"]


# --- hours that do not add up ---

def test_total_that_does_not_add_up_is_a_doubt_for_the_teacher():
    data = good()
    data["faculty"][0]["total_hours"] = 16
    [doubt] = found(data, "hours_mismatch")
    assert doubt["rows"] == [1] and "Dr. A. Example" in doubt["question"] and "15" in doubt["question"] and "16" in doubt["question"]
    assert doubt["severity"] == "ask"


def test_subject_hours_that_do_not_add_up_are_a_doubt_for_the_teacher():
    data = good()
    data["faculty"][0]["theory_subject_hours"] = [3, 3]
    [doubt] = found(data, "hours_mismatch")
    assert "6" in doubt["question"] and "9" in doubt["question"]


def test_a_teacher_with_no_hours_at_all_is_information():
    data = good()
    data["faculty"][1].update(theory_hours=0, lab_hours=0)
    [doubt] = found(data, "zero_hours")
    assert doubt["severity"] == "info" and doubt["rows"] == [2]


# --- the same teacher twice ---

def test_the_same_name_in_the_same_department_is_one_doubt_with_both_rows():
    data = good()
    data["faculty"].append(teacher("T003", "DR. A EXAMPLE"))
    [doubt] = found(data, "same_teacher")
    assert doubt["rows"] == [1, 3] and "merge" in doubt["accepts"] and doubt["severity"] == "ask"


def test_a_name_that_is_a_shorter_form_of_another_is_a_close_match():
    data = good()
    data["faculty"].append(teacher("T003", "A. B. Example"))
    assert [d["rows"] for d in found(data, "same_teacher")] == [[1, 3]]


def test_one_word_names_and_different_names_are_not_matched():
    data = good()
    data["faculty"] += [teacher("T003", "Example"), teacher("T004", "Dr. C. Other")]
    assert found(data, "same_teacher") == []


def test_the_same_name_in_two_departments_is_a_different_question():
    data = good()
    data["faculty"].append(teacher("T003", "Dr. A. Example", "Physics"))
    assert found(data, "same_teacher") == []
    [doubt] = found(data, "same_name_two_departments")
    assert doubt["rows"] == [1, 3] and "Mathematics" in doubt["question"] and "Physics" in doubt["question"]


def test_repeated_ids_are_a_doubt():
    data = good()
    data["faculty"][1]["faculty_id"] = "T001"
    assert found(data, "duplicate_id")[0]["rows"] == [2]


# --- between sheets ---

def test_a_teachers_subject_code_missing_from_the_subject_list_is_one_doubt_per_code():
    data = good()
    data["faculty"][0]["theory_subjects"] = ["MAT101", "XYZ999"]
    data["faculty"][1]["lab_subjects"] = ["xyz999"]
    [doubt] = found(data, "unknown_subject")
    assert doubt["rows"] == [1, 2] and "XYZ999" in doubt["question"].upper()


def test_a_joined_subject_code_in_the_subject_list_counts_for_each_code():
    data = good()
    data["subjects"].append(subject("KAN101/KAN102"))
    data["faculty"][0]["theory_subjects"] = ["MAT101", "KAN102"]
    assert found(data, "unknown_subject") == []


def test_subject_codes_are_not_checked_without_a_subject_list():
    data = good()
    del data["subjects"]
    assert found(data, "unknown_subject") == [] and found(data, "subject_without_teacher") == []


def test_a_subject_nobody_teaches_is_one_doubt_and_a_lab_needs_a_lab_teacher():
    data = good()
    data["subjects"].append(subject("CHE101"))
    data["faculty"][0]["lab_subjects"] = []
    [doubt] = found(data, "subject_without_teacher")
    assert doubt["severity"] == "blocks" and doubt["rows"] == [2, 4] and "CHE101" in doubt["question"] and "MAT101" in doubt["question"]


def test_an_activity_needs_no_teacher():
    data = good()
    data["subjects"].append(subject("LIB", "activity"))
    assert found(data, "subject_without_teacher") == []


def test_a_lab_room_that_is_not_in_the_room_list_is_one_doubt():
    data = good()
    data["labs"][0]["rooms"] = ["LAB1", "LAB9", "LAB8"]
    [doubt] = found(data, "lab_room_missing")
    assert "LAB9" in doubt["question"] and "LAB8" in doubt["question"] and "LAB1" not in doubt["question"] and "add_rows" in doubt["accepts"]


def test_a_lab_for_a_programme_no_subject_uses_is_a_doubt():
    data = good()
    data["labs"][0]["programme"] = "MECH"
    [doubt] = found(data, "lab_programme_unknown")
    assert doubt["sheet"] == "labs" and doubt["rows"] == [1] and "MECH" in doubt["question"]


def test_a_lab_with_no_programme_is_left_to_the_blank_check():
    data = good()
    del data["labs"][0]["programme"]
    assert found(data, "lab_programme_unknown") == []
    assert found(data, "blank_column")[0]["key"] == "programme"


def test_a_section_with_no_subjects_blocks():
    data = good()
    data["sections"].append({"section": "1ECE01", "programme": "ECE", "year": 1, "semester": 1, "students": 60, "lab_batches": 2})
    [doubt] = found(data, "section_without_subjects")
    assert doubt["severity"] == "blocks" and doubt["rows"] == [2] and "1ECE01" in doubt["question"]


def test_a_section_check_waits_for_the_sections():
    data = good()
    del data["sections"]
    assert found(data, "section_without_subjects") == [] and found(data, "hour_shortage") == []


def test_teachers_who_cannot_cover_the_theory_periods_are_a_doubt():
    data = good()
    data["faculty"][0]["theory_hours"] = 1
    data["faculty"][1]["theory_hours"] = 1
    [doubt] = found(data, "hour_shortage")
    assert doubt["severity"] == "blocks" and "theory" in doubt["question"] and "6" in doubt["question"] and "2" in doubt["question"]


def test_lab_periods_count_once_for_each_batch():
    data = good()
    data["subjects"][1]["periods_per_week"] = 2  # 2 periods x 2 batches = 4 lab hours needed
    data["faculty"][0]["lab_hours"] = 3
    data["faculty"][1]["lab_hours"] = 0
    [doubt] = found(data, "hour_shortage")
    assert "lab" in doubt["question"] and "4" in doubt["question"] and "3" in doubt["question"]


def test_enough_hours_means_no_shortage_doubt():
    assert found(good(), "hour_shortage") == []


def test_doubts_come_most_serious_first():
    data = good()
    data["faculty"][1].update(theory_hours=0, lab_hours=0)
    data["faculty"][0]["total_hours"] = 16
    del data["subjects"][0]["block_periods"]
    assert [d["severity"] for d in check(data)] == ["blocks", "ask", "info"]
