"""Match a WSSS weather observation against the two most recent reports."""

import re

STATION = "https://tgftp.nws.noaa.gov/data/observations/metar/stations/WSSS.TXT"
REFERENCE = "https://aviationweather.gov/api/data/metar?ids=WSSS&hours=2&format=raw"


def normalize(line):
    return " ".join(line.split()).removeprefix("METAR ").removeprefix("SPECI ")


def metar_score(reports, text):
    if (
        not isinstance(reports, list)
        or len(reports) != 2
        or not all(
            isinstance(r, str) and re.fullmatch(r"WSSS [0-9]{6}Z [A-Z0-9 /+.-]{8,}", r)
            for r in reports
        )
        or reports[0][:12] == reports[1][:12]
    ):
        raise ValueError("Expected two distinct WSSS observations")
    return 100 if any(normalize(line) in reports for line in text.splitlines()) else 0
