# Read an SDMX Arrow response in R.
#
#   Rscript read_sdmx_arrow.R --url "https://<host>/rest/data/<flow>/<key>"
#   Rscript read_sdmx_arrow.R --file sample.arrows
#
# Requires the arrow package; httr2 only for --url. Version 1 serves public
# data only, so no credentials are used here. R has no decimal type: decimal
# OBS_VALUE columns become doubles when converted to a data frame.

library(arrow)

media_type <- "application/vnd.apache.arrow.stream"
profile <- "sdmx-dict-zstd"
accept <- paste0(media_type, ";profile=", profile)

# An Arrow IPC stream ends with a continuation marker and a zero length. The
# extension writes it only after a fully successful response, so its absence
# means the response was interrupted even if HTTP reported success.
end_of_stream <- as.raw(c(0xff, 0xff, 0xff, 0xff, 0x00, 0x00, 0x00, 0x00))

args <- commandArgs(trailingOnly = TRUE)
if (length(args) != 2 || !(args[1] %in% c("--url", "--file"))) {
  stop("usage: Rscript read_sdmx_arrow.R --url <sdmx data url> | --file <stream>")
}

if (args[1] == "--url") {
  library(httr2)
  resp <- request(args[2]) |>
    req_headers(Accept = accept) |>
    req_timeout(300) |>
    req_perform()
  content_type <- gsub(" ", "", resp_header(resp, "Content-Type"))
  if (!startsWith(content_type, accept)) stop("Unexpected Content-Type: ", content_type)
  body <- resp_body_raw(resp)
} else {
  body <- readBin(args[2], "raw", file.info(args[2])$size)
}

n <- length(body)
if (n < 8 || !identical(body[(n - 7):n], end_of_stream)) {
  stop("Incomplete stream: no Arrow end-of-stream marker. Do not use this data.")
}

table <- read_ipc_stream(body, as_data_frame = FALSE)
meta <- table$schema$metadata
cat("rows:      ", format(table$num_rows, big.mark = ","), "\n")
cat("dataflow:  ", meta[["sdmx.dataflow"]], "\n")
cat("profile:   ", meta[["sdmx.arrow.profile"]], "\n")
print(table$schema)

# Coded columns arrive as factors; OBS_VALUE as double.
df <- as.data.frame(table)
print(head(df))
