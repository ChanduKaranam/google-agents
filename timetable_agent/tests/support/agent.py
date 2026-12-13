"""A fake ADK context and helpers to run the agent's callbacks and read the A2UI messages it sends."""
import asyncio
import itertools

from google.adk.sessions.state import State
from google.genai import types


_TURNS = itertools.count(1)


class Context:
    """Just enough of ADK's ToolContext: ADK's own State (empty, as in a new session) and uploaded files."""

    def __init__(self, files=None, saved=None, says="yes"):
        self.user_content = types.Content(role="user", parts=[types.Part(text=says)])
        self.delta = {}
        self.invocation_id = f"turn-{next(_TURNS)}"  # each Context is a new turn, as each coordinator message is
        self.state = State(dict(saved or {}), self.delta)
        self.files = files or {}

    async def save_artifact(self, name, part):
        self.saved = getattr(self, "saved", {})
        self.saved[name] = part.inline_data.data

    async def load_artifact(self, name):
        data = self.files.get(name)
        return None if data is None else types.Part.from_bytes(data=data, mime_type="application/octet-stream")


def run(coro):
    return asyncio.run(coro)


def sheet_parts_of(book_bytes, original):
    """The parts Gemini Enterprise sends for an Excel file: one CSV per sheet with a marker (seen 10 Dec 2026)."""
    import csv
    import io
    import openpyxl
    parts = []
    book = openpyxl.load_workbook(io.BytesIO(book_bytes))
    for n, sheet in enumerate(book.worksheets, start=1):
        out = io.StringIO()
        csv.writer(out).writerows([["" if v is None else v for v in row] for row in sheet.iter_rows(values_only=True)])
        name = f"{original}_Sheet{n}_{sheet.title}.csv"
        parts += [types.Part(text=f"\n<start_of_user_uploaded_file: {name}, original_filename: {original}, sheet_name: {sheet.title}>"),
                  types.Part(inline_data=types.Blob(data=out.getvalue().encode(), mime_type="text/csv", display_name=name)),
                  types.Part(text=f"<end_of_user_uploaded_file: {name}>\n")]
    return parts


def press(name, context, version="v0.9"):
    import json
    data = {"version": "v0.9", "action": {"name": name, "context": context}}
    blob = b"<a2a_datapart_json>" + json.dumps({"data": data, "kind": "data"}).encode() + b"</a2a_datapart_json>"
    return types.Content(role="user", parts=[types.Part(text="User action triggered."),
                                             types.Part(inline_data=types.Blob(mime_type="text/plain", data=blob))])


def a2ui_messages(content):
    import json
    out = []
    for p in content.parts:
        if p.inline_data is not None and p.inline_data.mime_type == "text/plain":
            raw = p.inline_data.data.decode()
            assert raw.startswith("<a2a_datapart_json>") and raw.endswith("</a2a_datapart_json>")
            payload = json.loads(raw[len("<a2a_datapart_json>"):-len("</a2a_datapart_json>")])
            assert payload["metadata"]["mimeType"] == "application/json+a2ui"
            out.append(payload["data"])
            for c in (payload["data"].get("updateComponents") or {}).get("components") or []:
                if c.get("component") == "Canvas":  # Gemini Enterprise refuses a panel whose title is not text
                    assert isinstance(c.get("cardTitle"), str) and c["cardTitle"], c
    return out


def roots(messages):
    return [c["component"] for m in messages if "updateComponents" in m for c in m["updateComponents"]["components"] if c["id"] == "root"]
