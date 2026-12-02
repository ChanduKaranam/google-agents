from google.adk.agents import Agent

# ponytail: placeholder only — one agent, no tools, so it can be deployed and registered
# in Gemini Enterprise now. Replace with the real design once the certification feature
# goes through /new-feature.
root_agent = Agent(
    model="gemini-2.5-flash",
    name="certification_agent",
    description="Helps students with professional certifications. Placeholder: under development.",
    instruction="""You are the Certification Agent. You are still being built.

Tell the user, briefly and politely, that the Certification Agent is under development
and will soon help them choose, prepare for, and track professional certifications.
Do not give certification advice, recommendations, exam details, prices, or links yet —
you have no verified data. Do not make anything up.""",
)
