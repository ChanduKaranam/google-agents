"""The Gemini models the agent uses: a fast one for the chat, a stronger one for reading messy files (`ask`, `see`)."""
import mimetypes
from functools import cached_property

from google.adk.models import Gemini
from google.genai import Client, types


CHAT_MODEL = "gemini-3.5-flash-lite"  # the conversation: fast (about 1-3 s a reply, measured 10 Dec 2026)
READER_MODEL = "gemini-3.8-flash"     # reading messy sheets, text, pictures and PDFs: stronger, slower, used only for uploads


class GlobalGemini(Gemini):
    """Served from the `global` location, as for the other agents here."""

    @cached_property
    def api_client(self) -> Client:
        return Client(enterprise=True, location="global")


_CLIENT = None


def _client():
    """One client for the whole server: a client made for one call is closed when it is dropped, sometimes before its
    request is sent ("Cannot send a request, as the client has been closed", seen 11 Dec 2026)."""
    global _CLIENT
    if _CLIENT is None:
        _CLIENT = Client(enterprise=True, location="global")
    return _CLIENT


def ask(prompt: str) -> str:
    """The AI function the file readers use for sheets the program cannot read. Only called when one is uploaded."""
    return _client().models.generate_content(model=READER_MODEL, contents=prompt).text


def understand(prompt: str) -> str:
    """The AI that reads what the coordinator typed in a panel box (step 6 answers); returns JSON text. Fast model."""
    config = types.GenerateContentConfig(response_mime_type="application/json", temperature=0)
    return _client().models.generate_content(model=CHAT_MODEL, contents=prompt, config=config).text


def see(prompt: str, path: str) -> str:
    """The AI function for pictures and PDFs."""
    mime = mimetypes.guess_type(path)[0] or "application/octet-stream"
    with open(path, "rb") as handle:
        part = types.Part.from_bytes(data=handle.read(), mime_type=mime)
    return _client().models.generate_content(model=READER_MODEL, contents=[part, prompt]).text
