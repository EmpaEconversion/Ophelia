"""Tests for the liquid chromatography reader."""

from datetime import UTC, datetime
from pathlib import Path

import openpyxl

from ophelia.readers import lc


# TODO: Get a real data file. Currently based on yadg test data.
def _write_empalc(path: Path, pages: list[list[list[str]]]) -> None:
    wb = openpyxl.Workbook()
    wb.remove(wb.active)
    for i, rows in enumerate(pages, start=1):
        ws = wb.create_sheet(f"Page {i}")
        for row in rows:
            ws.append(row)
    wb.save(path)


def test_times_are_filename_start_plus_offset(tmp_path: Path) -> None:
    """Samples at 0 and 1 h after a 13:40 +0200 start are at 11:40 and 12:40 UTC."""
    path = tmp_path / "2025-06-17-13-40-00+0200_run_LC-data.xlsx"
    methods = ["acq", "1", "int", "1"]
    _write_empalc(
        path,
        [
            [["Report version", "2"]],
            [
                [
                    "Line#",
                    "Location",
                    "Injection Date",
                    "Acq Method Name",
                    "Acq Method Version",
                    "Injection DA Method Name",
                    "Injection DA Method Version",
                    "Time offset",
                    "Sample Name",
                ],
                ["1", "A1", "x", *methods, "00:00:00", "s1"],
                ["2", "A2", "x", *methods, "01:00:00", "s2"],
            ],
            [
                ["Line#", "Sample Name", "Compound", "Peak Height", "Area", "Concentration", "RT [min]"],
                ["1", "s1", "Formic acid", "1", "1", "0.5", "5"],
                ["2", "s2", "Formic acid", "1", "1", "1.5", "5"],
            ],
        ],
    )

    df = lc.read(path)

    assert df["Unix Time / s"].to_list() == [
        datetime(2025, 6, 17, 11, 40, tzinfo=UTC).timestamp(),
        datetime(2025, 6, 17, 12, 40, tzinfo=UTC).timestamp(),
    ]
    assert df["Concentration HCOOH / mmol/L"].to_list() == [0.5, 1.5]
