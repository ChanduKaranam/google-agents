"""Who is asking: a roster row (faculty or student) for the caller, or None.

The role comes from the signed-in email looked up in the college roster. Whether
Gemini Enterprise gives an A2A agent that email is still open: in July 2026 it
sent none, so ADK's user id was `A2A_USER_<conversation>`. When a real email
arrives as the user id, it is used as is.
"""

import os

# shortcut: one email for EVERY caller who arrives without one, so faculty and
# student flows can be tried in GE before identity works. Dev deploys only;
# remove once GE passes the signed-in email (or an in-agent sign-in exists).
DEV_ACT_AS_ENV = "CERT_DEV_ACT_AS"


def resolve(user_id: str | None, store, env=os.environ) -> dict | None:
    email = user_id if user_id and "@" in user_id else env.get(DEV_ACT_AS_ENV)
    return store.get_person(email) if email else None
