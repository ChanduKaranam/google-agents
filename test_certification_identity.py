"""Offline checks for reading the signed-in email. Run: .venv/bin/python test_certification_identity.py"""
import sys

from certification_agent import identity

failed = []


def check(label, ok):
    print(("ok   " if ok else "FAIL ") + label)
    if not ok:
        failed.append(label)


CLIENT = "123-abc.apps.googleusercontent.com"
calls = []


def good(token):
    calls.append(token)
    return {"aud": CLIENT, "azp": CLIENT, "email": "Student@College.edu", "email_verified": "true",
            "scope": "openid https://www.googleapis.com/auth/userinfo.email", "expires_in": "3000"}


def reset():
    identity._cache.clear()
    calls.clear()


# --- the header ---------------------------------------------------------------------------------------------------------
check("bearer token is read", identity.bearer_token({"Authorization": "Bearer abc"}) == "abc")
check("header name is case-insensitive", identity.bearer_token({"authorization": "bearer abc"}) == "abc")
check("no header, no token", identity.bearer_token({}) is None and identity.bearer_token(None) is None)
check("a non-bearer scheme is ignored", identity.bearer_token({"authorization": "Basic abc"}) is None)
check("an empty bearer is ignored", identity.bearer_token({"authorization": "Bearer "}) is None)
check("the serverless token header is not an identity",
      identity.bearer_token({"x-serverless-authorization": "Bearer abc"}) is None)

# --- verifying ------------------------------------------------------------------------------------------------------------
reset()
check("a good token gives a lower-cased email", identity.verify_token("t1", CLIENT, good) == "student@college.edu")
check("a token for another client is refused",
      identity.verify_token("t2", CLIENT, lambda t: {**good(t), "aud": "other", "azp": "other"}) is None)
check("an unverified email is refused",
      identity.verify_token("t3", CLIENT, lambda t: {**good(t), "email_verified": "false"}) is None)
check("a token with no email is refused",
      identity.verify_token("t4", CLIENT, lambda t: {k: v for k, v in good(t).items() if k != "email"}) is None)
check("no client id configured refuses everything", identity.verify_token("t5", None, good) is None
      and identity.verify_token("t5", "", good) is None)


def boom(token):
    raise OSError("google unreachable")


check("a failed lookup is 'unknown', not an error", identity.verify_token("t6", CLIENT, boom) is None)

# --- cache ----------------------------------------------------------------------------------------------------------------
reset()
clock = [1000.0]
now = lambda: clock[0]  # noqa: E731
identity.verify_token("same", CLIENT, good, now)
identity.verify_token("same", CLIENT, good, now)
check("a second turn does not call Google again", len(calls) == 1)
clock[0] += identity.CACHE_SECONDS + 1
identity.verify_token("same", CLIENT, good, now)
check("the cache expires", len(calls) == 2)
identity.verify_token("other-token", CLIENT, good, now)
check("another token is looked up separately", len(calls) == 3)
reset()
identity.verify_token("bad", CLIENT, boom, now)
identity.verify_token("bad", CLIENT, good, now)
check("a failure is not cached", len(calls) == 1)
check("the token itself is not stored as a cache key", all("same" != k and "bad" != k for k in identity._cache))

# --- from headers -----------------------------------------------------------------------------------------------------------
reset()
check("email from headers", identity.email_from_headers({"authorization": "Bearer h1"}, CLIENT, good) == "student@college.edu")
check("no bearer means no email", identity.email_from_headers({"x-forwarded-for": "1.2.3.4"}, CLIENT, good) is None)

# --- real users versus sentinels --------------------------------------------------------------------------------------------
check("an email is a real user", identity.is_real_user("student@college.edu"))
check("the A2A sentinel is not", not identity.is_real_user("A2A_USER_ctx-123"))
check("the default placeholder is not", not identity.is_real_user("default-user-id"))
check("empty is not", not identity.is_real_user("") and not identity.is_real_user(None))

# --- the real converter, with a real A2A request -----------------------------------------------------------------------------
from a2a.server.agent_execution import RequestContext  # noqa: E402
from a2a.server.context import ServerCallContext  # noqa: E402
from a2a.types import Message, MessageSendParams, Part, Role, TextPart  # noqa: E402

import os  # noqa: E402

os.environ[identity.CLIENT_ID_ENV] = CLIENT
convert = identity.build_request_converter()


def request(headers):
    message = Message(message_id="m1", role=Role.user, context_id="ctx-9", parts=[Part(root=TextPart(text="hi"))])
    return RequestContext(request=MessageSendParams(message=message), context_id="ctx-9", task_id="t-9",
                          call_context=ServerCallContext(state={"headers": headers}))


reset()
real_verify = identity._tokeninfo
identity._tokeninfo = good  # the converter calls Google through this function
try:
    out = convert(request({"authorization": "Bearer conv1"}))
    check("converter makes the email the user id", out.user_id == "student@college.edu")
    out = convert(request({"x-serverless-authorization": "Bearer svc"}))
    check("without a user token the sentinel stays", out.user_id.startswith("A2A_USER_"))
    identity._tokeninfo = lambda t: {**good(t), "aud": "someone-else", "azp": "someone-else"}
    out = convert(request({"authorization": "Bearer conv2"}))
    check("a token for another client does not set the user id", out.user_id.startswith("A2A_USER_"))
finally:
    identity._tokeninfo = real_verify

if failed:
    print(f"\n{len(failed)} FAILED")
    sys.exit(1)
print("\nall checks passed")
