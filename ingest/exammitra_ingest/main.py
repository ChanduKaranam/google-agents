"""ExamMitra ingest CLI.

  uv run python -m exammitra_ingest.main --dry-run     # parse+validate+counts only
  uv run python -m exammitra_ingest.main               # full load into Firestore
  uv run python -m exammitra_ingest.main --skip-embed  # load without Vertex embeddings
"""

from __future__ import annotations

import json
import sys

from . import chunks as chunks_mod
from . import config, model, parsers


def build_all():
    af = parsers.parse_afternoon()
    mo = parsers.parse_morning()
    fa = parsers.parse_faculty()
    tt = parsers.parse_timetable()

    sections, occ_a = model.build_afternoon(af.rows, config.SEATING_XLSX.name)
    groups, occ_m = model.build_morning(mo.rows, config.SEATING_XLSX.name)
    rooms = model.build_rooms(af.rows, occ_a, occ_m, config.SEATING_XLSX.name)
    papers = model.build_exam_papers(tt.rows, config.TIMETABLE_CSV.name)
    faculty = model.build_faculty(fa.rows, config.FACULTY_XLSX.name)
    depts = model.build_departments()
    gaps = model.build_data_gaps()
    aliases = model.build_aliases(sections, groups)
    exam = model.build_exam()
    kn = chunks_mod.build_chunks(sections, groups, rooms, papers, faculty, gaps)

    rejects = {"afternoon": af.rejects, "morning": mo.rejects,
               "faculty": fa.rejects, "timetable": tt.rejects}
    return dict(sections=sections, seating_groups=groups, rooms=rooms,
                exam_papers=papers, faculty=faculty, departments=depts,
                data_gaps=gaps, aliases=aliases, exams=exam,
                knowledge_chunks=kn), rejects


def main():
    dry = "--dry-run" in sys.argv
    skip_embed = "--skip-embed" in sys.argv
    data, rejects = build_all()

    print("== counts ==")
    for k, v in data.items():
        print(f"  {k}: {len(v)}")
    nrej = sum(len(v) for v in rejects.values())
    print(f"  rejects: {nrej}")
    if nrej:
        config.REPORTS.mkdir(parents=True, exist_ok=True)
        rp = config.REPORTS / "rejects.json"
        rp.write_text(json.dumps(rejects, indent=1, default=str))
        print(f"  reject report: {rp}")
        for ds, rows in rejects.items():
            for r in rows[:5]:
                print(f"    [{ds}] row {r['source_row']}: {r['reason']}")

    if dry:
        print("\n== sample chunks ==")
        for cid, c in list(data["knowledge_chunks"].items())[:2]:
            print(f"-- {cid}: {c['content'][:160]}")
        return

    from . import load
    db = load.get_db()
    results = []
    for coll in ("exams", "exam_papers", "sections", "seating_groups", "rooms",
                 "faculty", "departments", "aliases", "data_gaps"):
        res = load.load_collection(db, coll, data[coll], coll,
                                   rejects.get(coll, []), "local-ingest")
        results.append(res)
        print("loaded", res)
    res = load.load_chunks(db, data["knowledge_chunks"], "local-ingest", skip_embed)
    results.append(res)
    print("loaded", res)


if __name__ == "__main__":
    main()
