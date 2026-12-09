"""TB-03 screen test: a made-up sample week, drawn three ways. Throwaway; delete after TB-03."""
import io

import openpyxl
from openpyxl.styles import PatternFill
from PIL import Image, ImageDraw

DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat"]
PERIODS = ["P1", "P2", "P3", "P4", "P5", "P6", "P7"]
SYMBOL = {"ok": "🟩", "clash": "🟥", "doubt": "🟨"}
COLOUR = {"ok": "C6EFCE", "clash": "FFC7CE", "doubt": "FFEB9C"}

# (day, period) -> (text, state). Made-up data only.
SAMPLE = {
    ("Mon", "P1"): ("MAT Dr A", "ok"), ("Mon", "P2"): ("PHY Dr B", "ok"),
    ("Tue", "P1"): ("PHY Dr B", "clash"), ("Tue", "P3"): ("CHE Dr C", "ok"),
    ("Wed", "P2"): ("LAB Dr D", "doubt"), ("Thu", "P4"): ("MAT Dr A", "ok"),
    ("Fri", "P5"): ("ENG Dr E", "ok"), ("Sat", "P1"): ("MAT Dr A", "ok"),
}


def move(cells, text, day, period):
    """Move the class whose text starts with `text` to (day, period). Returns new cells."""
    # ponytail: first match wins; the real builder moves by section and subject id.
    src = next((k for k, v in cells.items() if v[0].upper().startswith(text.upper())), None)
    if src is None or (day, period) in cells:
        raise ValueError("class not found or slot already taken")
    new = dict(cells)
    new[(day, period)] = (new.pop(src)[0], "ok")
    return new


def symbol_table(cells):
    rows = ["| | " + " | ".join(DAYS) + " |", "|---|" + "---|" * len(DAYS)]
    for p in PERIODS:
        row = [f"{SYMBOL[cells[d, p][1]]} {cells[d, p][0]}" if (d, p) in cells else "⬜" for d in DAYS]
        rows.append(f"| {p} | " + " | ".join(row) + " |")
    return "\n".join(rows)


def grid_png(cells):
    w, h, x0, y0 = 150, 56, 70, 40
    im = Image.new("RGB", (x0 + w * len(DAYS) + 10, y0 + h * len(PERIODS) + 10), "white")
    dr = ImageDraw.Draw(im)
    for i, d in enumerate(DAYS):
        dr.text((x0 + i * w + 10, 14), d, fill="black")
    for j, p in enumerate(PERIODS):
        dr.text((10, y0 + j * h + 20), p, fill="black")
        for i, d in enumerate(DAYS):
            cell = cells.get((d, p))
            box = [x0 + i * w, y0 + j * h, x0 + (i + 1) * w - 4, y0 + (j + 1) * h - 4]
            dr.rectangle(box, fill="#" + COLOUR[cell[1]] if cell else "#F2F2F2", outline="#888")
            if cell:
                dr.text((box[0] + 8, box[1] + 20), cell[0], fill="black")
    out = io.BytesIO()
    im.save(out, "PNG")
    return out.getvalue()


def grid_xlsx(cells):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Sample"
    ws.append([""] + DAYS)
    for p in PERIODS:
        ws.append([p] + [cells[d, p][0] if (d, p) in cells else "" for d in DAYS])
    for r, p in enumerate(PERIODS, start=2):
        for c, d in enumerate(DAYS, start=2):
            if (d, p) in cells:
                ws.cell(r, c).fill = PatternFill("solid", fgColor=COLOUR[cells[d, p][1]])
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()
