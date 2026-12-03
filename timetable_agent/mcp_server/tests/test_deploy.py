"""What a hosted deployment needs: plain JSON over HTTP, no file logging, a safe test dataset."""
import shutil
import sqlite3

import pytest
from mcp.server.auth.provider import AccessToken
from starlette.testclient import TestClient

from saptagiri_mcp.config import ROOT, Settings
from saptagiri_mcp.loader import add_users, anonymize
from saptagiri_mcp.repository.sqlite import SqliteRepository
from saptagiri_mcp.server import create_server, http_app

DB = ROOT / "data" / "timetable.db"
pytestmark = pytest.mark.skipif(not DB.exists(), reason="build the database first")
HOST = "my-project.uc.r.appspot.com"


class AnyToken:
    async def verify_token(self, token):
        return AccessToken(token=token, client_id="c", scopes=[], subject="student.cse@example.edu")


def settings(**extra):
    return Settings(auth_mode="google", google_client_id="c", public_url=f"https://{HOST}/mcp",
                    host="0.0.0.0", **extra)


def rpc(client, method, params, token="t"):
    headers = {"Accept": "application/json, text/event-stream", "Host": HOST,
               "MCP-Protocol-Version": "2025-06-18"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    return client.post("/mcp", headers=headers, json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params})


def test_http_answers_plain_json_on_public_host_and_logs_to_stderr(capsys):
    s = settings(log_path="-")
    with TestClient(http_app(create_server(s, verifier=AnyToken()), s)) as client:
        r = rpc(client, "tools/call", {"name": "whoami", "arguments": {}})
        assert rpc(client, "tools/list", {}, token=None).status_code == 401
    assert r.status_code == 200 and r.headers["content-type"].startswith("application/json")
    assert "mcp-session-id" not in r.headers
    assert r.json()["result"]["isError"] is False
    assert '"tool": "whoami"' in capsys.readouterr().err
    assert not (ROOT / "-").exists()


def test_anonymised_copy_holds_no_names(tmp_path):
    copy = shutil.copy(DB, tmp_path / "t.db")
    db = sqlite3.connect(copy)
    secrets = [v for row in db.execute("SELECT id,name FROM faculty") for v in row if len(v) > 5]
    secrets += [v for (v,) in db.execute("SELECT class_advisor FROM section") if v and len(v) > 5]
    db.close()
    anonymize(copy)
    raw = (tmp_path / "t.db").read_bytes()
    assert not [s for s in secrets if s.encode() in raw]
    db = sqlite3.connect(copy)
    assert db.execute("SELECT count(*) FROM teaching t JOIN faculty f ON f.id=t.faculty_id").fetchone()[0] == 1238
    assert db.execute("SELECT faculty_id FROM app_user WHERE role='faculty'").fetchone()[0].startswith("faculty")
    db.close()
    assert len(SqliteRepository(copy).find_faculty("Faculty AAB")) == 1


def test_users_file_adds_accounts_and_rejects_bad_rows(tmp_path):
    copy = shutil.copy(DB, tmp_path / "t.db")
    anonymize(copy)
    users = tmp_path / "users.csv"
    users.write_text("email,role,section,batch,faculty_name\n"
                     "a@example.edu,student,1CSE02,B2,\n"
                     "b@example.edu,faculty,,,Faculty AAA\n")
    add_users(copy, users)
    db = sqlite3.connect(copy)
    assert db.execute("SELECT section,batch FROM app_user WHERE email='a@example.edu'").fetchone() == ("1CSE02", "B2")
    assert db.execute("SELECT faculty_id FROM app_user WHERE email='b@example.edu'").fetchone()[0]
    db.close()
    for bad in ("c@example.edu,student,9XYZ99,,", "d@example.edu,faculty,,,Nobody Here"):
        users.write_text("email,role,section,batch,faculty_name\n" + bad + "\n")
        with pytest.raises(ValueError):
            add_users(copy, users)


def test_image_ships_no_data_and_runs_google_firestore():
    # TICKET-001: real faculty names and keys must never be baked into the container image.
    for ignore in (".gcloudignore", ".dockerignore"):
        assert "data/" in (ROOT / ignore).read_text().splitlines(), f"{ignore} must exclude data/"
    dockerfile = (ROOT / "Dockerfile").read_text()
    assert "AUTH_MODE=google" in dockerfile and "DATA_BACKEND=firestore" in dockerfile
    assert "AUTH_MODE=none" not in dockerfile and "access_key" not in dockerfile


def test_server_imports_without_dev_packages():
    # The image installs only requirements.txt; openpyxl (workbook parsing) is dev-only.
    # Found when the first Firestore revision crashed on start (TICKET-001).
    import subprocess
    import sys
    code = ("import sys; sys.modules['openpyxl'] = None; "
            "import saptagiri_mcp.server, saptagiri_mcp.repository.firestore")
    result = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
