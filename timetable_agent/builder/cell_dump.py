"""Read an Excel file as plain cells with addresses (TB-04c).

The AI reads the dump as text, and the program checks any cell the AI cites against `read_cells`.
"""
import re

import openpyxl
from openpyxl.utils.cell import column_index_from_string, coordinate_from_string


def _clean(value):
    if isinstance(value, str):
        return re.sub(r"\s+", " ", value).strip() or None
    if isinstance(value, float) and value.is_integer():
        return int(value)
    return value


def read_cells(path):
    """{sheet name: {"B7": value}} for every filled cell. Text is tidied; 4.0 becomes 4."""
    book = openpyxl.load_workbook(path, data_only=True)
    result = {}
    for sheet in book:
        cells = {}
        for row in sheet.iter_rows():
            for cell in row:
                value = _clean(cell.value)
                if value is not None:
                    cells[cell.coordinate] = value
        result[sheet.title] = cells
    return result


def _order(address):
    column, row = coordinate_from_string(address)
    return row, column_index_from_string(column)


def dump_text(cells):
    """One line per cell, row by row: `B7: Dr. A. Example`."""
    return "\n".join(f"{address}: {cells[address]}" for address in sorted(cells, key=_order))


def by_rows(cells):
    """{row number: {column letter: value}}, in row order."""
    rows = {}
    for address in sorted(cells, key=_order):
        column, row = coordinate_from_string(address)
        rows.setdefault(row, {})[column] = cells[address]
    return rows
