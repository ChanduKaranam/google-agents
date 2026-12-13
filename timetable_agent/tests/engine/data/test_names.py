"""Which subject names are the same subject, spelled a little differently (pairs from the university's own files)."""
import pytest

from timetable_builder.engine.data.names import same_name


@pytest.mark.parametrize("a, b", [
    ("Intelletual Property Rights", "Intellectual Property Rights"), ("Computer aided Engineering Graphics", "Computer Aided Engg Graphics Lab"),
    ("Mathematics -I", "Mathematics I"), ("Environmental Science Engineering", "Environmental Science and Engineering"),
    ("Basics of Electronic engineering lab", "Basics of Electronics Engineering LAB"), ("Database Management Systems", "Data Base Management Systems Lab")])
def test_the_same_subject(a, b):
    assert same_name(a, b) and same_name(b, a)


@pytest.mark.parametrize("a, b", [
    ("Mathematics I", "Mathematics II"), ("Basics of Electrical Engineering", "Basics of Electronics Engineering"), ("Microeconomics", "Macroeconomics"),
    ("Engineering Physics", "Engineering Chemistry"), ("Data Structures", "Data Structures and Algorithms"), ("Physics 1", "Physics 2"), ("", ""), ("Lab", "Lab")])
def test_two_subjects(a, b):
    assert not same_name(a, b)
