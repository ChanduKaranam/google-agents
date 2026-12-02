"""Pick the data backend. To use the real database, add an adapter and register it here."""
from ..config import Settings
from .base import TimetableRepository


def _sqlite(settings: Settings) -> TimetableRepository:
    from .sqlite import SqliteRepository
    return SqliteRepository(settings.sqlite_path)


BACKENDS = {"sqlite": _sqlite}


def create_repository(settings: Settings) -> TimetableRepository:
    if settings.data_backend not in BACKENDS:
        raise ValueError(f"Unknown DATA_BACKEND '{settings.data_backend}'. Available: {', '.join(BACKENDS)}")
    return BACKENDS[settings.data_backend](settings)
