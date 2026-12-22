"""Cekura public v1 caller inputs from the pinned Parquet file."""

from pathlib import Path


def callers():
    lines = Path(__file__).with_name("callers.tsv").read_text().splitlines()
    records = dict(line.split("\t") for line in lines)
    if len(records) != 45 or len(lines) != 45 or not all(k.isdecimal() for k in records):
        raise ValueError("Incomplete caller inventory")
    return records
