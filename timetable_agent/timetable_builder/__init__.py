"""Timetable Builder: guides a timetable coordinator through building a university timetable in six steps, in the
Gemini Enterprise chat with a side panel (A2UI).

  engine/  the program: reads files, checks the data, places classes, writes reports. Plain Python, no AI of its own, no ADK.
  ui/      the side-panel screens (A2UI messages), built from the engine's results.
  agent/   the ADK agent: the model's instructions, the tools it may call, and the callbacks that run the steps.

Importing this package does not import ADK; only `timetable_builder.agent` does.
"""
