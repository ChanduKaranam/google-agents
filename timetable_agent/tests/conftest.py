import openpyxl
import pytest
from openpyxl.utils import get_column_letter


@pytest.fixture
def make_book(tmp_path):
    """make_book("a.xlsx", {"Sheet": {"B3": "x"} or [[row], [row]]}) writes a small Excel file; returns its path."""
    def make(name, sheets):
        book = openpyxl.Workbook()
        book.remove(book.active)
        for title, cells in sheets.items():
            sheet = book.create_sheet(title)
            if isinstance(cells, list):  # a list of rows; None or [] leaves a blank
                cells = {f"{get_column_letter(c)}{r}": v for r, row in enumerate(cells, 1)
                         for c, v in enumerate(row, 1) if v is not None}
            for address, value in cells.items():
                sheet[address] = value
        path = tmp_path / name
        book.save(path)
        return path
    return make
