"""Who is calling: the signed-in user's email, taken from the OAuth token Gemini Enterprise forwards.

Gemini Enterprise sends the user's token in the standard `Authorization: Bearer ...` header
only when the agent is registered with an OAuth authorization resource (here:
`projects/318133471646/locations/global/authorizations/certification-agent`, scopes `openid`
and `email`). Cloud Run passes that header to the container unchanged. The token is an
opaque access token, not a signed JWT, so it is checked by asking Google
(https://oauth2.googleapis.com/tokeninfo), as Google's A2A registration guide describes.

Without a verified token the user id stays the `A2A_USER_<conversation>` sentinel that
ADK assigns, which is not a person. This module never invents an identity.

`to_a2a()` builds a bare Starlette app with no authentication, so ADK cannot see the header
itself. The request converter below reads it from the call context
(`call_context.state["headers"]`), as Job_Helper_agent/identity.py does.
"""

import hashlib
import json
import logging
import os
import time
import urllib.parse
import urllib.request

logger = logging.getLogger(__name__)

TOKENINFO_URL = "https://oauth2.googleapis.com/tokeninfo"
CLIENT_ID_ENV = "CERT_OAUTH_CLIENT_ID"
CACHE_SECONDS = 300
SENTINEL_PREFIX = "A2A_USER_"

_cache: dict[str, tuple[float, str | None]] = {}


def bearer_token(headers: dict | None) -> str | None:
    """The token in an `Authorization: Bearer ...` header, or None. Header names are case-insensitive."""
    for name, value in (headers or {}).items():
        if str(name).lower() == "authorization":
            scheme, _, token = str(value).strip().partition(" ")
            if scheme.lower() == "bearer" and token.strip():
                return token.strip()
    return None


def _tokeninfo(token: str) -> dict:
    """Ask Google about a token. POST, so the token never appears in a URL or a log."""
    body = urllib.parse.urlencode({"access_token": token}).encode()
    request = urllib.request.Request(TOKENINFO_URL, data=body, method="POST")
    with urllib.request.urlopen(request, timeout=5) as response:  # noqa: S310 - fixed https URL
        return json.loads(response.read())


def verify_token(token: str, client_id: str | None, fetch=None, now=time.time) -> str | None:
    """The verified email for a token, or None.

    Accepted only when Google says the token was issued to OUR OAuth client (`aud` or `azp`),
    and carries a verified email. Results are cached for a few minutes, keyed by a hash of
    the token, so a chat does not call Google on every turn.
    """
    if not client_id:  # no client id to compare with: refuse rather than accept any token
        return None
    fetch = fetch or _tokeninfo  # looked up now, not when the module loaded
    key = hashlib.sha256(token.encode()).hexdigest()
    cached = _cache.get(key)
    if cached and cached[0] > now():
        return cached[1]
    email = None
    try:
        info = fetch(token)
        issued_to = {info.get("aud"), info.get("azp")}
        verified = str(info.get("email_verified")).lower() == "true"
        if client_id in issued_to and verified and info.get("email"):
            email = str(info["email"]).strip().lower()
    except Exception:  # noqa: BLE001 - an unreachable Google or a bad token both mean "unknown"
        logger.warning("Could not verify the user token", exc_info=False)
        return None  # a failure is not cached: the next turn tries again
    _cache[key] = (now() + CACHE_SECONDS, email)
    return email


def email_from_headers(headers: dict | None, client_id: str | None = None, fetch=None,
                       now=time.time) -> str | None:
    token = bearer_token(headers)
    if token is None:
        return None
    return verify_token(token, client_id or os.environ.get(CLIENT_ID_ENV), fetch, now)


def build_request_converter():
    """A request converter that makes the verified email the user id.

    Imports ADK here so the checks above run without it.
    """
    from google.adk.a2a.converters.part_converter import convert_a2a_part_to_genai_part
    from google.adk.a2a.converters.request_converter import convert_a2a_request_to_agent_run_request

    def convert(request, part_converter=convert_a2a_part_to_genai_part):
        run_request = convert_a2a_request_to_agent_run_request(request, part_converter)
        call_context = getattr(request, "call_context", None)
        state = getattr(call_context, "state", None) or {}
        headers = state.get("headers", {})
        email = email_from_headers(headers)
        # TEMPORARY, for the first real Gemini Enterprise call: header NAMES and yes/no answers
        # only, never a value. Logged at WARNING because nothing configures logging for this
        # package, so info() would be dropped. Remove once the sign-in is confirmed.
        logger.warning(
            "a2a request headers=%s has_bearer=%s identity_found=%s client_id_set=%s",
            sorted(str(name).lower() for name in headers),
            bearer_token(headers) is not None,
            email is not None,
            bool(os.environ.get(CLIENT_ID_ENV)),
        )
        if email:  # only on a real find: otherwise the A2A_USER_ sentinel stays and nothing is guessed
            run_request.user_id = email
        return run_request

    return convert


def is_real_user(user_id: str | None) -> bool:
    """True for an email; False for ADK's per-conversation sentinel and the default placeholder."""
    return bool(user_id) and "@" in user_id and not user_id.startswith(SENTINEL_PREFIX)
