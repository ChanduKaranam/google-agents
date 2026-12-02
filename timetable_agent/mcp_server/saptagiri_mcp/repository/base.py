"""The only interface the MCP tools use. Every database adapter implements it.

All methods are read-only and see only the published timetable version.
Slot dicts: section, day, start_time, end_time, subject, subject_name, room, room_b1, room_b2,
            faculty (list of {batch, faculty_id, name}).
"""
from abc import ABC, abstractmethod


class TimetableRepository(ABC):
    @abstractmethod
    def version(self) -> dict:
        """semester, effective_from, source"""

    @abstractmethod
    def user(self, email: str) -> dict | None:
        """email, role, section, batch, faculty_id, faculty_name"""

    @abstractmethod
    def sections(self, programme: str | None = None) -> list[dict]:
        """code, programme, cycle, class_advisor"""

    @abstractmethod
    def section_slots(self, section: str, day: str | None = None) -> list[dict]:
        """Slots of one section, ordered by day and time."""

    @abstractmethod
    def faculty_slots(self, faculty_id: str, day: str | None = None) -> list[dict]:
        """Slots taught by one person. Lab slots of the other batch are excluded."""

    @abstractmethod
    def find_faculty(self, text: str) -> list[dict]:
        """faculty_id, name for every name containing all words of the text."""

    @abstractmethod
    def sections_taught(self, faculty_id: str) -> set[str]:
        """Section codes taught by one person."""
