import re

_TITLE = re.compile(r"^\s*(dr|mrs|mr|ms|prof)\b\.?\s*", re.I)


def faculty_key(name: str) -> str:
    """Match spellings that differ only in title, spacing, dots or case. No fuzzy merging."""
    return re.sub(r"[^a-z]", "", _TITLE.sub("", name).lower())


def clean_name(name: str) -> str:
    return " ".join(name.replace(".", ". ").split()).strip(" -/:")
