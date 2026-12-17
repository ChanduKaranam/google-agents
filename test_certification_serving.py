"""Offline checks for how the certification agent is served over A2A.

Run with: .venv/bin/python test_certification_serving.py
"""

from certification_agent import card, runtime


def test_a2a_http_server_deps_are_installed():
    # google-adk[a2a] omits a2a-sdk[http-server]; without it the container dies
    # at startup while every import test passes.
    import sse_starlette  # noqa: F401


def test_card_points_at_the_public_host_and_declares_a2ui_v0_8():
    loaded = card.load_agent_card("cert-xyz.a.run.app", "https")
    assert loaded.url == "https://cert-xyz.a.run.app/"
    uris = [e.uri for e in loaded.capabilities.extensions]
    # Gemini Enterprise renders v0.8 only (verified live 2026-07-28).
    assert uris == ["https://a2ui.org/a2a-extension/a2ui/v0.8"]
    assert loaded.name == "certification_agent"


def test_refuses_to_advertise_localhost_on_cloud_run():
    assert card.require_public_host(None, None) == "localhost:8080"
    assert card.require_public_host("x.run.app", "svc") == "x.run.app"
    try:
        card.require_public_host(None, "certification-agent")
    except RuntimeError:
        return
    raise AssertionError("served a localhost card on Cloud Run")


def test_runtime_refuses_to_start_without_persistent_sessions():
    # In-memory sessions on Cloud Run lose a conversation between instances.
    try:
        runtime.require_env({"GOOGLE_CLOUD_PROJECT": "p"})
    except RuntimeError as e:
        assert "AGENT_ENGINE_ID" in str(e)
        return
    raise AssertionError("started without session storage")


def test_runtime_refuses_in_memory_store_on_cloud_run():
    # Without Firestore every instance would hold its own copy of the data.
    env = {"GOOGLE_CLOUD_PROJECT": "p", "GOOGLE_CLOUD_LOCATION": "us-central1",
           "AGENT_ENGINE_ID": "1", "K_SERVICE": "svc"}
    try:
        runtime.require_env(env)
    except RuntimeError as e:
        assert "CERT_FIRESTORE_PROJECT" in str(e)
        return
    raise AssertionError("started on Cloud Run with the in-memory store")


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            print(f"ok  {name}")
    print("\nall checks passed")
