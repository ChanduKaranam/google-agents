"""MCP server.  Local:  python -m saptagiri_mcp.server        (stdio)
               HTTP:    python -m saptagiri_mcp.server --http  (Streamable HTTP at /mcp)
"""
import json
import sys
import time
from pathlib import Path

from mcp.server.auth.middleware.auth_context import get_access_token
from mcp.server.auth.settings import AuthSettings
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations

from .auth import GoogleTokenVerifier
from .config import Settings
from .repository import create_repository
from .service import BadRequest, Denied, TimetableService

INSTRUCTIONS = (
    "Read-only first-year timetable for Sapthagiri NPS University. Answer only from tool results. "
    "Use get_my_timetable for 'my' questions. If a result is ambiguous, ask the user. "
    "The data covers first-year classes only, so never state that a person or room is free.")


NO_SIGN_IN = (
    " There is no sign-in, so you do not know who the user is. For 'my' questions ask for their section "
    "and lab batch (B1 or B2), or their faculty name, and reuse the answer for the rest of the conversation.")

# Plain JSON with no session: any instance can answer any request, and no connection is held open.
HTTP_OPTIONS = {"json_response": True, "stateless_http": True}


def create_server(settings: Settings | None = None, repository=None, verifier=None) -> MCPServer:
    settings = settings or Settings.from_env()
    service = TimetableService(repository or create_repository(settings), settings)
    auth = {}
    if settings.auth_mode == "google":
        auth = {"token_verifier": verifier or GoogleTokenVerifier(settings.google_client_id),
                "auth": AuthSettings(issuer_url="https://accounts.google.com",
                                     resource_server_url=settings.public_url,
                                     validate_token_resource=False)}
    server = MCPServer("saptagiri-timetable",
                       instructions=INSTRUCTIONS + (NO_SIGN_IN if settings.auth_mode == "none" else ""), **auth)
    read_only = ToolAnnotations(read_only_hint=True, destructive_hint=False, open_world_hint=False)

    def caller() -> str:
        """Identity comes from the verified token (or dev setting), never from a tool argument."""
        if settings.auth_mode == "none":
            return "anonymous"
        if settings.auth_mode == "dev":
            return settings.dev_user_email
        token = get_access_token()
        return token.subject if token else ""

    def run(tool, action, **args):
        email, outcome = caller(), "ok"
        try:
            return action(email, **args)
        except Denied as e:
            outcome = "denied"
            raise ToolError(str(e)) from None
        except BadRequest as e:
            outcome = "bad_request"
            raise ToolError(str(e)) from None
        except Exception:
            outcome = "error"
            print(f"{tool} failed", file=sys.stderr)
            import traceback
            traceback.print_exc()
            raise ToolError("The timetable data is unavailable right now.") from None
        finally:
            _log(settings.log_path, {"time": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "user": email,
                                     "tool": tool, "args": args, "outcome": outcome})

    @server.tool(annotations=read_only)
    def whoami() -> dict:
        """The signed-in user's role, section, batch or faculty name."""
        return run("whoami", service.whoami)

    @server.tool(annotations=read_only)
    def get_my_timetable(day: str | None = None) -> dict:
        """The signed-in student's or faculty member's own timetable. day: Monday-Friday, optional."""
        return run("get_my_timetable", service.my_timetable, day=day)

    @server.tool(annotations=read_only)
    def get_section_timetable(section: str, day: str | None = None, batch: str | None = None) -> dict:
        """Timetable of a section such as 1CSE01. day is optional. batch (B1 or B2) keeps only
        that lab batch's room and faculty."""
        return run("get_section_timetable", service.section_timetable, section=section, day=day, batch=batch)

    @server.tool(annotations=read_only)
    def get_faculty_timetable(faculty_name: str, day: str | None = None) -> dict:
        """First-year classes of a faculty member, found by name. day is optional."""
        return run("get_faculty_timetable", service.faculty_timetable, faculty_name=faculty_name, day=day)

    @server.tool(annotations=read_only)
    def get_class_details(subject: str, section: str | None = None, batch: str | None = None) -> dict:
        """When, where and with whom a subject or lab is taught. subject: code (PSC, PSCL) or name.
        section defaults to the signed-in student's section. batch: B1 or B2, optional."""
        return run("get_class_details", service.class_details, subject=subject, section=section, batch=batch)

    @server.tool(annotations=read_only)
    def list_sections(programme: str | None = None) -> dict:
        """Section codes, optionally for one programme (CSE, ECE, EEE, AIML, AIDS, DAS)."""
        return run("list_sections", service.sections, programme=programme)

    return server


def _log(path, entry):
    """LOG_PATH=- writes to stderr, for hosts with a read-only disk. stdout belongs to stdio mode."""
    if path == "-":
        print(json.dumps(entry), file=sys.stderr, flush=True)
        return
    log = Path(path)
    log.parent.mkdir(parents=True, exist_ok=True)
    with log.open("a") as f:
        f.write(json.dumps(entry) + "\n")


def http_options(settings: Settings) -> dict:
    if settings.auth_mode == "none":
        return {**HTTP_OPTIONS, "streamable_http_path": f"/mcp/{settings.access_key}"}
    return HTTP_OPTIONS


def http_app(server: MCPServer, settings: Settings):
    """The same web app that --http runs, for tests."""
    return server.streamable_http_app(host=settings.host, **http_options(settings))


def main():
    settings = Settings.from_env()
    server = create_server(settings)
    if "--http" in sys.argv:
        server.run("streamable-http", host=settings.host, port=settings.port, **http_options(settings))
    else:
        server.run("stdio")


if __name__ == "__main__":
    main()
