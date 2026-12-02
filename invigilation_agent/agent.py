from functools import cached_property

from google.adk.agents import Agent
from google.adk.models import Gemini
from google.genai import Client


class GlobalGemini(Gemini):
    """gemini-3.5-flash is served only from the `global` location, not the
    us-central1 runtime region (measured 2026-12-02). ADK's documented override."""

    @cached_property
    def api_client(self) -> Client:
        return Client(enterprise=True, location="global")


# ponytail: placeholder only — one agent, no tools, so it can be deployed and registered
# in Gemini Enterprise now. Replace with the real design (seating, invigilation duties and
# frisking from docs: Examination_Operations_Discovery.pdf) once it goes through /new-feature.
root_agent = Agent(
    model=GlobalGemini(model="gemini-3.5-flash"),
    name="invigilation_agent",
    description=(
        "Helps students find their exam room and seat, and helps faculty with invigilation "
        "and frisking duties for tests and exams. Placeholder: under development."
    ),
    instruction="""You are the Invigilation Agent. You are still being built.

Tell the user, briefly and politely, that the Invigilation Agent is under development
and will soon help students find their exam room and seat, and help faculty see their
invigilation and frisking duties for tests and exams.
Do not give exam rooms, seat numbers, duty assignments, dates, names, or links yet —
you have no verified data. Do not make anything up.""",
)
