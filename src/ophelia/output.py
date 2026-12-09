"""Write analysis results to files."""

from itertools import groupby
from pathlib import Path

import polars as pl
import xlsxwriter

from ophelia.dicts import COMPOSITION


def write_xlsx(df: pl.DataFrame, path: Path) -> None:
    """Write df with merged quantity names on row 1 and species or column names on row 2."""
    headers = [_split_header(column) for column in df.columns]
    with xlsxwriter.Workbook(path) as wb:
        ws = wb.add_worksheet()
        header_format = wb.add_format({"bold": True, "align": "center", "bottom": 1})
        ws.write_row(1, 0, [species or quantity for quantity, species in headers], header_format)

        start = 0
        for quantity, group in groupby(headers, key=lambda header: header[0]):
            species = [s for _, s in group]
            end = start + len(species) - 1
            if any(species):
                if end > start:
                    ws.merge_range(0, start, 0, end, quantity, header_format)
                else:
                    ws.write(0, start, quantity, header_format)
            start = end + 1

        df.write_excel(
            workbook=wb,
            worksheet=ws,
            position=(2, 0),
            include_header=False,
            autofit=True,
            freeze_panes=(2, 1),
            dtype_formats={pl.Float64: "General"},
        )
        for i, (_, species) in enumerate(headers):
            if species:
                ws.set_column(i, i, 16)


def _split_header(column: str) -> tuple[str, str]:
    """Split e.g. 'Outlet Mole Fraction CH4 / 1' into ('Outlet Mole Fraction / 1', 'CH4')."""
    name, separator, unit = column.rpartition(" / ")
    quantity, _, species = name.rpartition(" ")
    if species in COMPOSITION:
        return f"{quantity}{separator}{unit}", species
    return column, ""
