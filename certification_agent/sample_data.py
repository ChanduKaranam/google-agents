"""Sample roster and certification for local runs and the first dev deploy.

Placeholder until the college sends its roster. The profile links are the pilot
links shared on 2026-12-11; the student emails and names are made up, so the
collector's name check stays off for them (no `name`).
"""

GENAI_LEADER = {
    "id": "1951",
    "host": "www.skills.google",
    "name": "Generative AI Leader Certification",
    "courses": [
        {"id": "1268", "name": "Gen AI: Beyond the Chatbot"},
        {"id": "1265", "name": "Gen AI: Unlock Foundational Concepts"},
        {"id": "1261", "name": "Gen AI: Navigate the Landscape"},
        {"id": "1266", "name": "Gen AI Apps: Transform Your Work"},
        {"id": "1267", "name": "Gen AI Agents: Transform Your Organization"},
    ],
}

FACULTY = [{"email": "bhanuprakash@tilicho.in", "name": "Bhanu Prakash", "role": "faculty"}]

_PILOT_PROFILES = [
    "cb9d9919-cc9b-4ff9-94d9-f5c8d0c5c1a2",
    "3bd17550-1060-4ef2-b14b-bc8a346ddccf",
    "ab4b9490-e646-4e35-8f50-2213f0eb287d",
    "a629a5a8-7df6-423b-98c1-094f77daa4f1",
    "ac09a7aa-ad80-4bf0-85dd-d879e48e707d",
    "193b193a-32de-48d3-903a-ee02e8c38b6c",
    "dbe792a8-c460-4aac-aaf3-a0003f9a0bfd",
]

STUDENTS = [
    {"email": f"pilot{n}@example.edu", "role": "student", "section": "Pilot",
     "profile_url": f"https://www.skills.google/public_profiles/{uuid}"}
    for n, uuid in enumerate(_PILOT_PROFILES, start=1)
] + [
    # One student with no link yet, so "no profile" shows up in every view.
    {"email": "pilot8@example.edu", "role": "student", "section": "Pilot"},
]


def seed(store) -> None:
    store.save_path(GENAI_LEADER)
    for person in FACULTY + STUDENTS:
        store.upsert_person(person)
