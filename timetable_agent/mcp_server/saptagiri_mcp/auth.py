"""Verify the Google access token Gemini Enterprise forwards for the signed-in user."""
import asyncio
import json
import time
import urllib.parse
import urllib.request

from mcp.server.auth.provider import AccessToken

TOKENINFO = "https://oauth2.googleapis.com/tokeninfo"


def fetch_tokeninfo(token: str) -> dict:
    body = urllib.parse.urlencode({"access_token": token}).encode()
    with urllib.request.urlopen(urllib.request.Request(TOKENINFO, data=body), timeout=10) as r:
        return json.load(r)


class GoogleTokenVerifier:
    def __init__(self, client_id: str, fetch=fetch_tokeninfo):
        self.client_id, self.fetch = client_id, fetch

    async def verify_token(self, token: str) -> AccessToken | None:
        try:
            info = await asyncio.to_thread(self.fetch, token)
            expires = int(info.get("exp") or time.time() + int(info["expires_in"]))
        except Exception:
            return None
        if (info.get("aud") != self.client_id or str(info.get("email_verified")).lower() != "true"
                or not info.get("email") or expires <= time.time()):
            return None
        return AccessToken(token=token, client_id=info["aud"], scopes=str(info.get("scope", "")).split(),
                           expires_at=expires, subject=info["email"], claims={"email": info["email"]})
