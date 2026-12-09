"""Tests for the flow reader."""

from datetime import UTC, datetime
from pathlib import Path

from ophelia.readers import flow

DATA = Path(__file__).parent / "data"


def test_custom_logger() -> None:
    """The example's first row is 1750160569.5032308 s and 19.937 smL/min in mBar, kept as logged."""
    df = flow.read(DATA / "example1" / "input" / "collection-U2-flow.csv")

    assert df.row(0) == (1750160569.5032308, 19.937)


def test_drycal_overnight(tmp_path: Path) -> None:
    """A DryCal export crossing midnight on 17 June, Zurich summer time (UTC+2)."""
    path = tmp_path / "20250617-run-flow.csv"
    path.write_text(
        "Product,Defender  530+  \n"
        "Serial Number,000000\n"
        "\n"
        "Sample,DryCal smL/min ,DryCal Avg. smL/min ,Temp. Deg C,Pressure mBar ,Time,\n"
        "1,20.0,20.0,25.0,970.000,11:59:00 PM,\n"
        "2,21.0,20.5,25.0,970.000,12:01:00 AM,\n"
    )

    df = flow.read(path)

    assert df["Unix Time / s"].to_list() == [
        datetime(2025, 6, 17, 21, 59, tzinfo=UTC).timestamp(),
        datetime(2025, 6, 17, 22, 1, tzinfo=UTC).timestamp(),
    ]
    assert df["Outlet Flow Rate / smL/min"].to_list() == [20.0, 21.0]
