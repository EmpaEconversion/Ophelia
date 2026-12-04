"""Slice and prepare files (data from a single run experiment) for yadg and dgpost."""

import json
import shutil
import time
import traceback
import zipfile
from datetime import datetime, timedelta
from pathlib import Path

import pandas as pd
import pytz

from ophelia._files import visible_glob


def stage_manager(
    folder_path: str | Path, folder_name: str, show_error: bool = False
) -> dict[str, dict[str, dict]]:
    """Slice pressure, temperature and flow data in one experiment folder for yadg.

    Flow is parsed as the custom logger format, falling back to DryCal. The folder is copied to
    Recipe/data_for_dgbowl/<folder_name>/data only if the flow file was written.

    Returns:
        {folder_name: {"pass": [...], "failed": [...], "proceed": bool}}, naming which of Flow,
        Temperature and Pressure were sliced and whether the folder goes on to yadg/dgpost.

    """
    folder_path = Path(folder_path)
    pass_status = []
    failed_status = []
    if show_error == True:
        try:
            praser_pressure(folder_path)
        except Exception:
            traceback.print_exc()
        try:
            praser_temp(folder_path)
        except Exception:
            traceback.print_exc()
        try:
            praser_flow_custom(folder_path)
        except:
            try:
                praser_flow_drycal(folder_path)
            except Exception:
                traceback.print_exc()
    else:
        try:
            praser_pressure(folder_path)
        except:
            pass
        try:
            praser_temp(folder_path)
        except:
            pass
        try:
            praser_flow_custom(folder_path)
        except:
            try:
                praser_flow_drycal(folder_path)
            except:
                pass

    # Check the success of slicing flow, temp and pressure data.
    status_report = {}
    pass_status = []
    failed_status = []
    if any(p.name.endswith("flow_for_yadg.csv") for p in folder_path.iterdir()):
        pass_status.append("Flow")
        proceed = True
    else:
        failed_status.append("Flow")
        proceed = False
    if any(p.name.endswith("temperature_for_yadg.csv") for p in folder_path.iterdir()):
        pass_status.append("Temperature")
    else:
        failed_status.append("Temperature")

    if any(p.name.endswith("pressure_for_yadg.csv") for p in folder_path.iterdir()):
        pass_status.append("Pressure")
    else:
        failed_status.append("Pressure")
    if proceed == True:
        move_from_folder = folder_path
        move_to_folder = Path("Recipe/data_for_dgbowl") / folder_name / "data"
        shutil.copytree(move_from_folder, move_to_folder)
    status_report[folder_name] = {"pass": pass_status, "failed": failed_status, "proceed": proceed}

    return status_report


def praser_temp(folder_path: str | Path) -> None:
    """Write temperature_for_yadg.csv from the PicoLog '*-temperature.csv' export."""
    folder_path = Path(folder_path)
    # find the original temp file and read it as a dataframe.
    for fln in folder_path.iterdir():
        if "-temperature.csv" in fln.name:
            temp_file_path = fln
    df_original = pd.read_csv(temp_file_path)
    # Create a new dataframe to transfer the desired data
    df_transfer = pd.DataFrame()
    df_transfer.insert(0, "", df_original["Unnamed: 0"])
    # TODO this loop overwrites the Cell temperature (C) column every time - double check
    for unit_num in range(1, 13):
        try:
            df_transfer.insert(1, "Cell temperature (C)", df_original[f"Unit {unit_num} Last (C)"])
        except:
            pass
    df_transfer.insert(2, "Room temperature (C)", df_original["RT-external Last (C)"])
    # Export df_transfer to csv
    df_transfer.to_csv(folder_path / "temperature_for_yadg.csv", index=False)


def praser_pressure(folder_path: str | Path) -> None:
    """Write pressure_for_yadg.csv from the '*-pressure.txt' or '*-pressure.csv' log.

    Times are offset by the start time in '*-pressurelog.txt', read as local time.
    Only the gas and liquid columns of the last unit in the file are written.
    """
    folder_path = Path(folder_path)
    try:
        pressure_file = visible_glob(folder_path, "*-pressure.txt")[0]
        pressure_df = pd.read_csv(pressure_file, sep="\t")
    except:
        pressure_file = visible_glob(folder_path, "*-pressure.csv")[0]
        pressure_df = pd.read_csv(pressure_file)
    pressure_log_files = visible_glob(folder_path, "*-pressurelog.txt")
    if not pressure_log_files:
        raise FileNotFoundError("No pressure log file found.")

    with pressure_log_files[0].open() as f:
        # TODO start time is timezone naive, use local time - only works if local time = instrument time
        last_line = f.readlines()[-1]
        start_time_str = last_line.split(" Start Graph ")[0]
        start_time = datetime.strptime(start_time_str, "%m/%d/%Y %H:%M:%S.%f")
        start_time_unix = int(time.mktime(start_time.timetuple()))

    reactor_columns = [col for col in pressure_df.columns if "Gas(Read)[mbar]" in col or "Liquid(Read)[mbar]" in col]

    # TODO: new_df gets overwritten every loop, only the last is returned??
    for column in reactor_columns:
        # TODO this doesn't work from reactors >=10 - but I think only 8 in set up.
        reactor_name = column[:2]
        new_file_name = f"{reactor_name}-pressure.csv"
        new_file_path = folder_path / new_file_name
        timestamps = pressure_df["Time [s]"] + start_time_unix

        new_df = pd.DataFrame(
            {
                "": timestamps,
                "Gas(Read)[mbar]": pressure_df[f"{reactor_name}Gas(Read)[mbar]"],
                "Liquid(Read)[mbar]": pressure_df[f"{reactor_name}Liquid(Read)[mbar]"],
            }
        )

    new_df.to_csv(folder_path / "pressure_for_yadg.csv", index=False)


def drycal_convert(filepath: str | Path) -> pd.DataFrame:
    """Read a DryCal flow CSV into 'Time' (Unix timestamp) and 'Flow (nml per min)' columns.

    The date comes from the filename's YYYYMMDD prefix; clock times are read in the local timezone.
    TODO: Check if local timezone is a sensible choice
    """
    # Read the CSV file, skipping the first 3 lines
    df = pd.read_csv(filepath, skiprows=3)

    # Create new DataFrame
    new_df = pd.DataFrame()


    # TODO the datetime is timezone naive, and it silently corrupts if measurements go past midnight
    # Extract date string from filename and convert date string to datetime object
    filename = Path(filepath).name

    try:
        date_str = filename.split("_")[0]
        date = datetime.strptime(date_str, "%Y%m%d")
    except:
        date_str = filename.split("-")[0]
        date = datetime.strptime(date_str, "%Y%m%d")

    # Convert time data to seconds

    time_in_sec = df["Time"].apply(lambda t: datetime.strptime(t, "%I:%M:%S %p").time())
    time_in_sec = time_in_sec.apply(
        lambda t: timedelta(hours=t.hour, minutes=t.minute, seconds=t.second).total_seconds()
    )

    # Add UTC timestamp to new DataFrame
    new_df["Time"] = date.timestamp() + time_in_sec

    # Add flow data to new DataFrame
    new_df["Flow (nml per min)"] = df["DryCal smL/min "]

    return new_df


def retrieve_timestamps(zip_filepath: str | Path) -> list[float]:
    """Return the runTimeStamp of each .fusion-data file in a GC zip as Unix timestamps.

    Adapted from Empa-17_3.
    """
    timestamps = []

    # Open the zip file
    with zipfile.ZipFile(zip_filepath, "r") as z:
        # Iterate over files in the zip file
        for filename in z.namelist():
            # Only process files with .fusion-data extension
            if filename.endswith(".fusion-data"):
                with z.open(filename) as json_file:
                    data = json.load(json_file)
                    if "runTimeStamp" in data:
                        timestamp = data["runTimeStamp"]
                        # The format should be 'yyyy-mm-ddThh:nn:ss.msZ'
                        if isinstance(timestamp, str) and len(timestamp) >= 24:
                            # Parse string into datetime object
                            dt = datetime.strptime(timestamp, "%Y-%m-%dT%H:%M:%S.%fZ")
                            # Make it aware of its timezone
                            dt = dt.replace(tzinfo=pytz.UTC)
                            # Convert datetime object to Unix timestamp
                            unix_timestamp = dt.timestamp()
                            timestamps.append(unix_timestamp)

    return timestamps


def filter_data_drycal(df: pd.DataFrame, gc_sampling_times: list[float], removal_window: float = 75) -> pd.DataFrame:
    """Drop DryCal flow readings within removal_window seconds either side of each GC run."""
    # Initialize a mask to mark the rows to keep
    mask = pd.Series([True] * len(df), index=df.index)

    # For each gc sampling time, update the mask to exclude rows within removal window
    for gc_time in gc_sampling_times:
        mask = mask & ((df["Time"] < (gc_time - removal_window)) | (df["Time"] > (gc_time + removal_window)))

    # Apply the mask to the dataframe to filter rows
    new_df = df[mask]

    # Reset the index of the new DataFrame and drop the old index
    new_df = new_df.reset_index(drop=True)

    return new_df


def praser_flow_drycal(folder_path: str | Path, removal_window: float = 75) -> None:
    """Write flow_for_yadg.csv from a DryCal '*flow.csv', dropping readings near each GC run."""
    folder_path = Path(folder_path)
    df_formatted_flow = drycal_convert(visible_glob(folder_path, "*flow.csv")[0])
    gc_time = retrieve_timestamps(visible_glob(folder_path, "*GC.zip")[0])
    df_sliced = filter_data_drycal(df=df_formatted_flow, gc_sampling_times=gc_time, removal_window=removal_window)
    df_sliced.to_csv(folder_path / "flow_for_yadg.csv", index=False)


def filter_data_custom(
    df: pd.DataFrame, gc_sampling_times: list[float], removal_window: float = 120, collecting_window: float = 150
) -> pd.DataFrame:
    """Keep custom-logger flow readings from removal_window to removal_window + collecting_window after each GC run.

    Both windows are in seconds.
    """
    # Initialize a mask to mark the rows to keep
    mask = pd.Series([False] * len(df), index=df.index)
    # For each gc sampling time, update the mask to include the desired data.
    for gc_time in gc_sampling_times:
        mask = mask | (
            (df["Unix timestamp"] > gc_time + removal_window)
            & (df["Unix timestamp"] < gc_time + removal_window + collecting_window)
        )
    # Apply the mask to the dataframe to filter rows
    new_df = df[mask]
    # Reset the index of the new DataFrame and drop the old index
    new_df = new_df.reset_index(drop=True)

    return new_df


def get_Vstd(Vm: float, Pm: float, Tm: float) -> float:
    """Convert a flow Vm measured at Pm (kPa) and Tm (°C) to standard conditions (0 °C, 1013.25 mbar).

    Adapted from Empa-17.
    """
    return (Pm * 10 / 1013.25) * (273.15 / (273.15 + Tm)) * Vm


def flow_adjust(df_flow: pd.DataFrame) -> pd.DataFrame:
    """Return 'Unix timestamp' and 'Flow', converting rows logged in kPa to standard flow with get_Vstd.

    Rows logged in mBar are kept unchanged. Adapted from Empa-17.
    """
    df_flow_adj = pd.DataFrame({"Unix timestamp": [], "Flow": []})
    for idx in range(len(df_flow)):
        # TODO if unit is not mBar or kPa this uses the previous rows value, probably unexpected
        if df_flow["Unit of pressure"][idx] == "mBar":
            df_append = pd.DataFrame(
                {"Unix timestamp": [df_flow["Unix timestamp"][idx]], "Flow": [df_flow["Flow"][idx]]}
            )
        elif df_flow["Unit of pressure"][idx] == "kPa":
            df_append = pd.DataFrame(
                {
                    "Unix timestamp": [df_flow["Unix timestamp"][idx]],
                    "Flow": [
                        get_Vstd(
                            Vm=df_flow["Flow"][idx],
                            Pm=df_flow["Measured flow pressure"][idx],
                            Tm=df_flow["Measured flow temperature"][idx],
                        )
                    ],
                }
            )
        df_flow_adj = pd.concat([df_flow_adj, df_append], ignore_index=True)
    return df_flow_adj


def praser_flow_custom(folder_path: str | Path, collecting_window: float = 150) -> None:
    """Write flow_for_yadg.csv from the custom logger's '*flow.csv', keeping a window after each GC run."""
    folder_path = Path(folder_path)
    df_flow = flow_adjust(pd.read_csv(visible_glob(folder_path, "*flow.csv")[0]))
    gc_time = retrieve_timestamps(visible_glob(folder_path, "*GC.zip")[0])
    df_flow_sliced = filter_data_custom(df_flow, gc_sampling_times=gc_time, collecting_window=collecting_window)
    df_flow_sliced = df_flow_sliced.rename(columns={"Unix timestamp": "Time"})
    df_flow_sliced = df_flow_sliced.rename(columns={"Flow": "Flow (nml per min)"})
    df_flow_sliced.to_csv(folder_path / "flow_for_yadg.csv", index=False)
