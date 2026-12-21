# Examples

Reading an SDMX Arrow response in Python and R. Both examples check the two
things every client should check: the Content-Type is the Arrow profile that
was requested, and the stream ends with the Arrow end-of-stream marker. A
response without that marker was interrupted, even if HTTP reported success.

## Try it offline

`make_sample_stream.py` writes a small stream of invented data with the flat
v1 layout. It is produced by pyarrow, not by the extension, so it is only for
trying the code; use real responses for any compatibility or performance claim.

```sh
pip install pyarrow pandas polars duckdb
python3 python/make_sample_stream.py sample.arrows
python3 python/read_sdmx_arrow.py --file sample.arrows --to pandas
Rscript r/read_sdmx_arrow.R --file sample.arrows
```

## Against an NSIWS with the extension

```sh
python3 python/read_sdmx_arrow.py --url "https://<host>/rest/data/<flow>/<key>" --to polars
Rscript r/read_sdmx_arrow.R --url "https://<host>/rest/data/<flow>/<key>"
```

The request carries one header:

```
Accept: application/vnd.apache.arrow.stream;profile=sdmx-dict-zstd
```

If the server does not offer Arrow for this query or installation, it answers
with its normal HTTP 406. See the [README](../README.md#scope-of-version-01-public-data-only)
for when Arrow is offered.

## Notes for analysts

- **pandas**: `table.to_pandas(types_mapper=pd.ArrowDtype)` keeps decimals exact
  and is several times faster than the default conversion, which creates
  Python `Decimal` objects.
- **polars, DuckDB, pyarrow**: decimals stay exact natively.
- **R**: there is no decimal type; `OBS_VALUE` becomes a double. Coded
  columns arrive as factors.
- **Text profiles** (`sdmx-text`, `sdmx-text-dict-zstd`) send `OBS_VALUE`
  as the published text, for values that do not fit decimal(28,10).
- Labels and other structure metadata are not in the stream; request them from
  the SDMX structure API as usual. The dataflow and DSD URNs are in the schema
  metadata (`sdmx.dataflow`, `sdmx.dsd`).
