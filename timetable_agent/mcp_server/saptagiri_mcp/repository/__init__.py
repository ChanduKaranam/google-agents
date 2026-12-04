"""Pick the data backend. To use the real database, add an adapter and register it here."""
from ..config import Settings
from .base import TimetableRepository


def _sqlite(settings: Settings) -> TimetableRepository:
    from .sqlite import SqliteRepository
    return SqliteRepository(settings.sqlite_path)


def _firestore(settings: Settings) -> TimetableRepository:
    from google.cloud import firestore  # imported only when used
    from .firestore import FirestoreRepository
    return FirestoreRepository(firestore.Client(project=settings.firestore_project or None,
                                                database=settings.firestore_database))


BACKENDS = {"sqlite": _sqlite, "firestore": _firestore}


def create_repository(settings: Settings) -> TimetableRepository:
    if settings.data_backend not in BACKENDS:
        raise ValueError(f"Unknown DATA_BACKEND '{settings.data_backend}'. Available: {', '.join(BACKENDS)}")
    return BACKENDS[settings.data_backend](settings)
