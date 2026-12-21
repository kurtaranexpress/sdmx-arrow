#!/usr/bin/env python3
"""Write a small, fictional Arrow stream with the flat v1 SDMX layout.

For trying the examples without a server. The data are invented: one
dataflow EXAMPLE:DF_SAMPLE(1.0), 4 areas x 2 indicators x 24 months.
The stream follows doc/spec/SDMX-ARROW-FLAT-V1.md (profile sdmx-dict-zstd),
but it is written by pyarrow, not by the extension: use a real response for
any compatibility or performance claim.

    python3 make_sample_stream.py sample.arrows
"""
import json
import sys
from decimal import Decimal

import pyarrow as pa

FLOW = "urn:sdmx:org.sdmx.infomodel.datastructure.Dataflow=EXAMPLE:DF_SAMPLE(1.0)"
DSD = "urn:sdmx:org.sdmx.infomodel.datastructure.DataStructure=EXAMPLE:DSD_SAMPLE(1.0)"
CODED = pa.dictionary(pa.int8(), pa.string())


def coded(values, codelist):
    # v1 dictionaries hold the whole codelist, ordered by code, in every batch.
    index = {code: i for i, code in enumerate(codelist)}
    return pa.DictionaryArray.from_arrays(pa.array([None if v is None else index[v] for v in values], pa.int8()),
                                          pa.array(codelist, pa.string()))


def main(path):
    areas, indicators, units = ["AA", "BB", "CC", "DD"], ["IND1", "IND2"], ["PC", "XDC"]
    statuses = ["A", "E", "P"]
    rows = []
    for a, area in enumerate(areas):
        for i, indicator in enumerate(indicators):
            for month in range(24):
                period = f"{2024 + month // 12}-{month % 12 + 1:02d}"
                value = Decimal(100 + 10 * a + i) + Decimal(month) / Decimal(4)
                status = statuses[(a + month) % 3]
                rows.append(("M", area, indicator, period, value, status, units[i]))
    freq, area, ind, period, value, status, unit = map(list, zip(*rows))

    schema = pa.schema([
        pa.field("FREQ", CODED, nullable=False),
        pa.field("REF_AREA", CODED, nullable=False),
        pa.field("INDICATOR", CODED, nullable=False),
        pa.field("TIME_PERIOD", pa.string(), nullable=False),
        pa.field("OBS_VALUE", pa.decimal128(28, 10)),
        pa.field("OBS_STATUS", CODED),
        pa.field("UNIT_MEASURE", CODED),
    ], metadata={
        "sdmx.dataflow": FLOW,
        "sdmx.dsd": DSD,
        "sdmx.layout": "sdmx-flat-v1",
        "sdmx.series_attributes": json.dumps(["UNIT_MEASURE"]),
        "sdmx.observation_attributes": json.dumps(["OBS_STATUS"]),
        "sdmx.arrow.profile": "DictionaryZstd",
    })
    batch = pa.record_batch([
        coded(freq, ["M"]), coded(area, sorted(areas)), coded(ind, sorted(indicators)),
        pa.array(period, pa.string()), pa.array(value, pa.decimal128(28, 10)),
        coded(status, sorted(statuses)), coded(unit, sorted(units)),
    ], schema=schema)
    options = pa.ipc.IpcWriteOptions(compression="zstd")
    with pa.OSFile(path, "wb") as sink, pa.ipc.new_stream(sink, schema, options=options) as writer:
        writer.write_batch(batch)
    print(f"wrote {path}: {batch.num_rows} fictional observations")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "sample.arrows")
