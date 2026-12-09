#!/bin/bash
# Health check for the tfserving service in compose.yaml: healthy once the model answers a prediction.
#
# Opening the REST port is not enough: the first prediction after the model loads takes several
# seconds (about 8 s on a laptop CPU, more when the CPU is busy), which can exceed the API's
# TFS_TIMEOUT. A 1x1-pixel prediction does that warm-up here, so the API only starts against a warm
# model. Later checks cost a few milliseconds. The image has no curl or wget, so bash speaks HTTP.
set -euo pipefail

MODEL_NAME=${MODEL_NAME:-ssd_mobilenet_v2}
body='{"instances": [[[[0, 0, 0]]]]}'

exec 3<>/dev/tcp/127.0.0.1/8501
printf 'POST /v1/models/%s:predict HTTP/1.1\r\nHost: localhost\r\nContent-Type: application/json\r\nContent-Length: %d\r\nConnection: close\r\n\r\n%s' \
    "$MODEL_NAME" "${#body}" "$body" >&3
read -r status_line <&3
[[ $status_line == *" 200 "* ]]
