"""Fixtures for the agent tests (these need ADK on the path)."""
import pytest


@pytest.fixture
def screen_on(monkeypatch):
    """The agent's file reader never calls the real AI in a test."""
    from support.data import NoAI
    from timetable_builder.agent import models
    monkeypatch.setattr(models, "ask", NoAI())
    monkeypatch.setattr(models, "understand", NoAI())  # step 6 answers then fall back to the program's own reading
