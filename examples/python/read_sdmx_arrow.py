#!/usr/bin/env python3
"""Read an SDMX Arrow response and turn it into a table.

Works against an NSIWS installation with the SDMX Arrow extension, or
offline with a stream file (for example one written by make_sample_stream.py).

    python3 read_sdmx_arrow.py --url "https://<host>/rest/data/<flow>/<key>"
    python3 read_sdmx_arrow.py --file sample.arrows --to pandas

Requires pyarrow. pandas, polars or duckdb are needed only for --to.
Version 1 serves public data only, so no credentials are used here.
"""
import argparse
import json
import sys
import urllib.request

import pyarrow as pa

MEDIA_TYPE = "application/vnd.apache.arrow.stream"
PROFILES = ["sdmx-dict-zstd", "sdmx-zstd", "sdmx-text-dict-zstd", "sdmx-text", "none"]

# An Arrow IPC stream ends with a continuation marker and a zero length.
# The extension writes it only after a fully successful response, so its
# absence means the response was interrupted even if HTTP reported success.
END_OF_STREAM = b"\xff\xff\xff\xff\x00\x00\x00\x00"


def accept_header(profile):
    return MEDIA_TYPE if profile == "none" else f"{MEDIA_TYPE};profile={profile}"


def fetch(url, profile, timeout):
    request = urllib.request.Request(url, headers={"Accept": accept_header(profile)})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        content_type = response.headers.get("Content-Type", "")
        body = response.read()
    if not content_type.replace(" ", "").startswith(accept_header(profile)):
        raise SystemExit(f"Expected {accept_header(profile)}, server sent {content_type!r}")
    return body


def read_table(body):
    if not body.endswith(END_OF_STREAM):
        raise SystemExit("Incomplete stream: no Arrow end-of-stream marker. Do not use this data.")
    return pa.ipc.open_stream(body).read_all()


def describe(table):
    meta = {k.decode(): v.decode() for k, v in (table.schema.metadata or {}).items()}
    print(f"rows:        {table.num_rows:,}")
    print(f"dataflow:    {meta.get('sdmx.dataflow')}")
    print(f"dsd:         {meta.get('sdmx.dsd')}")
    print(f"profile:     {meta.get('sdmx.arrow.profile')}")
    print(f"series attributes:      {json.loads(meta.get('sdmx.series_attributes', '[]'))}")
    print(f"observation attributes: {json.loads(meta.get('sdmx.observation_attributes', '[]'))}")
    print("columns:")
    for field in table.schema:
        print(f"  {field.name:<16} {field.type}")


def preview(table, target):
    """First rows in the analyst's tool of choice."""
    if target == "pandas":
        import pandas as pd
        # ArrowDtype keeps the data in Arrow memory: decimals stay exact and
        # conversion is several times faster than the default object columns.
        return table.to_pandas(types_mapper=pd.ArrowDtype).head()
    if target == "polars":
        import polars as pl
        return pl.from_arrow(table).head()
    if target == "duckdb":
        import duckdb
        return duckdb.connect().from_arrow(table).limit(5)
    raise ValueError(target)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--url", help="SDMX REST data URL of an NSIWS with the Arrow extension")
    source.add_argument("--file", help="a saved Arrow IPC stream")
    parser.add_argument("--profile", choices=PROFILES, default="sdmx-dict-zstd", help="Arrow profile to request")
    parser.add_argument("--to", choices=["pandas", "polars", "duckdb"], help="also show the first rows in this tool")
    parser.add_argument("--timeout", type=float, default=300)
    args = parser.parse_args()

    if args.url:
        body = fetch(args.url, args.profile, args.timeout)
    else:
        with open(args.file, "rb") as f:
            body = f.read()
    table = read_table(body)
    describe(table)
    if args.to:
        print(preview(table, args.to))
    return 0


if __name__ == "__main__":
    sys.exit(main())
