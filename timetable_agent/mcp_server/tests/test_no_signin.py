"""Pilot mode: no sign-in, the agent asks who the user is. A secret address keeps strangers out."""
import json

import anyio
import pytest
from mcp import Client
from starlette.testclient import TestClient

from saptagiri_mcp.config import ROOT, Settings
from saptagiri_mcp.server import create_server, http_app

pytestmark = pytest.mark.skipif(not (ROOT / "data" / "timetable.db").exists(), reason="build the database first")
KEY = "test-key-0123456789-abcdefghij"


def settings(tmp_path, **extra):
    return Settings(auth_mode="none", access_key=KEY, log_path=str(tmp_path / "log.jsonl"), **extra)


def call(tmp_path, tool, args=None):
    async def go():
        async with Client(create_server(settings(tmp_path))) as client:
            return await client.call_tool(tool, args or {})

    result = anyio.run(go)
    text = result.content[0].text
    return result.is_error, (text if result.is_error else json.loads(text))


def test_needs_a_long_key(tmp_path):
    env = {"AUTH_MODE": "none", "HOST": "0.0.0.0", "ACCESS_KEY_FILE": str(tmp_path / "key.txt")}
    for bad in ({}, {"ACCESS_KEY": "short"}, {"ACCESS_KEY": "has/slash-0123456789-abcdefghij"}):
        with pytest.raises(ValueError):
            Settings.from_env({**env, **bad})
    (tmp_path / "key.txt").write_text(KEY + "\n")
    assert Settings.from_env(env).access_key == KEY


def test_anyone_with_the_address_can_ask_by_section_and_batch(tmp_path):
    error, data = call(tmp_path, "get_section_timetable", {"section": "1CSE01", "batch": "b1"})
    assert not error and len(data["classes"]) == 30
    labs = [c for c in data["classes"] if c["subject"] == "PHYL"]
    assert all(c["room"] == "A1008" for c in labs)
    assert all(f.get("batch") == "B1" for c in labs for f in c["faculty"])
    error, data = call(tmp_path, "get_class_details", {"subject": "PHYL", "section": "1CSE01", "batch": "B2"})
    assert not error and all(c["room"] == "A1020" for c in data["classes"])
    assert not call(tmp_path, "get_faculty_timetable", {"faculty_name": "kumar"})[0]
    assert call(tmp_path, "get_section_timetable", {"section": "1CSE01", "batch": "B7"})[0]


def test_my_questions_tell_the_agent_what_to_ask(tmp_path):
    error, text = call(tmp_path, "get_my_timetable")
    assert error and "section" in text and "faculty name" in text
    assert "no sign-in" in create_server(settings(tmp_path)).instructions.lower()


def test_only_the_secret_address_answers(tmp_path):
    s = settings(tmp_path, host="0.0.0.0")
    body = {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "list_sections", "arguments": {}}}
    headers = {"Accept": "application/json, text/event-stream", "Host": "p.uc.r.appspot.com",
               "MCP-Protocol-Version": "2025-06-18"}
    with TestClient(http_app(create_server(s), s)) as client:
        assert client.post("/mcp", headers=headers, json=body).status_code == 404
        assert client.post("/mcp/wrong", headers=headers, json=body).status_code == 404
        r = client.post(f"/mcp/{KEY}", headers=headers, json=body)
    assert r.status_code == 200 and r.json()["result"]["isError"] is False
    assert json.loads((tmp_path / "log.jsonl").read_text().splitlines()[-1])["user"] == "anonymous"
