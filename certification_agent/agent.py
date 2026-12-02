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
# in Gemini Enterprise now. Replace with the real design once the certification feature
# goes through /new-feature.
root_agent = Agent(
    model=GlobalGemini(model="gemini-3.5-flash"),
    name="certification_agent",
    description="Helps students with professional certifications. Placeholder: under development.",
    instruction="""You are the Certification Agent. You are still being built.

Tell the user, briefly and politely, that the Certification Agent is under development
and will soon help them choose, prepare for, and track professional certifications.
Do not give certification advice, recommendations, exam details, prices, or links yet —
you have no verified data. Do not make anything up.""",
)
