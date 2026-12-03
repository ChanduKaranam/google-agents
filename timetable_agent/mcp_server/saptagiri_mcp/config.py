import os
import re
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


@dataclass(frozen=True)
class Settings:
    data_backend: str = "sqlite"
    sqlite_path: str = str(ROOT / "data" / "timetable.db")
    firestore_database: str = "(default)"
    snapshot_seconds: int = 300         # firestore: how often to check for a newly published version
    snapshot_dir: str = "/tmp/timetable"  # firestore: where the local SQLite copy is written
    auth_mode: str = "dev"              # dev | google | none
    access_key: str = ""                # none: secret last part of the address
    access_key_file: str = str(ROOT / "data" / "access_key.txt")
    dev_user_email: str = ""
    google_client_id: str = ""
    public_url: str = ""
    student_scope: str = "own"          # own | all
    faculty_scope: str = "own"          # own | all
    host: str = "127.0.0.1"
    port: int = 8765
    log_path: str = str(ROOT / "logs" / "queries.jsonl")

    @classmethod
    def from_env(cls, env=os.environ):
        values = {}
        for name, field in cls.__dataclass_fields__.items():
            if env.get(name.upper()):
                raw = env[name.upper()]
                values[name] = int(raw) if field.type in (int, "int") else raw
        if values.get("auth_mode") == "none" and not values.get("access_key"):
            key_file = Path(values.get("access_key_file", cls.access_key_file))
            if key_file.exists():
                values["access_key"] = key_file.read_text().strip()
        s = cls(**values)
        for name in ("student_scope", "faculty_scope"):
            if getattr(s, name) not in ("own", "all"):
                raise ValueError(f"{name.upper()} must be 'own' or 'all'")
        if s.auth_mode not in ("dev", "google", "none"):
            raise ValueError("AUTH_MODE must be 'dev', 'google' or 'none'")
        if s.auth_mode == "none" and not re.fullmatch(r"[A-Za-z0-9_-]{24,}", s.access_key):
            raise ValueError("AUTH_MODE=none needs an access key of 24+ letters, digits, - or _ "
                             "in ACCESS_KEY or data/access_key.txt")
        if s.auth_mode == "google" and not (s.google_client_id and s.public_url):
            raise ValueError("AUTH_MODE=google needs GOOGLE_CLIENT_ID and PUBLIC_URL")
        if s.auth_mode == "dev" and s.host not in ("127.0.0.1", "localhost", "::1"):
            raise ValueError("AUTH_MODE=dev is only allowed on a loopback address")
        return s
