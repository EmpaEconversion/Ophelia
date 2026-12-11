"""Write analysis results to files."""

from importlib.metadata import version
from itertools import groupby
from pathlib import Path

import polars as pl
import xlsxwriter

from ophelia.dicts import COMPOSITION
from ophelia.readers.metadata import Metadata


def write_xlsx(sheets: dict[str, pl.DataFrame], path: Path, meta: Metadata) -> None:
    """Write dataframes (GC, LC, EIS) and metadata to Excel sheets."""
    with xlsxwriter.Workbook(path, {"in_memory": True}) as wb:
        for name, df in sheets.items():
            _write_sheet(wb, name, df)

        ws_metadata = wb.add_worksheet("Metadata")
        ws_metadata.write_row(0, 0, ["Name", "Value", "Source"], wb.add_format({"bold": True, "bottom": 1}))
        ws_metadata.write_row(1, 0, ["Ophelia version", version("ophelia")])
        for i, (name, value) in enumerate(meta.values.items(), start=2):
            ws_metadata.write_row(i, 0, [name, value, meta.sources[name]])
        ws_metadata.autofit()


def _write_sheet(wb: xlsxwriter.Workbook, name: str, df: pl.DataFrame) -> None:
    """Write df to a new sheet, with a row of merged quantity names above the header if there are species."""
    headers = [_split_header(column) for column in df.columns]
    n_header = 2 if any(species for _, species in headers) else 1
    ws = wb.add_worksheet(name)
    header_format = wb.add_format({"bold": True, "align": "center", "bottom": 1})
    ws.write_row(n_header - 1, 0, [species or quantity for quantity, species in headers], header_format)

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
        position=(n_header, 0),
        include_header=False,
        autofit=True,
        freeze_panes=(n_header, 1),
        dtype_formats={pl.Float64: "General"},
    )
    for i, (_, header_species) in enumerate(headers):
        if header_species:
            ws.set_column(i, i, 16)


def _split_header(column: str) -> tuple[str, str]:
    """Split e.g. 'Outlet Mole Fraction CH4 / 1' into ('Outlet Mole Fraction / 1', 'CH4')."""
    name, separator, unit = column.rpartition(" / ")
    quantity, _, species = name.rpartition(" ")
    if species in COMPOSITION:
        return f"{quantity}{separator}{unit}", species
    return column, ""
