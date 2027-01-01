#!/bin/sh
# Check the shell status before reading the result. Keep input data out of logs.
set -eu
here=$(CDPATH='' cd -P "$(dirname "$0")" && pwd)
if [ "$#" -eq 1 ] && [ "$1" = --gate ]; then
    # Only this synthetic test expects a hold. A real release must stop here.
    code=0
    report=$(python3 -B "$here/../../studio/cli.py" run --stable --json-errors \
        --graph "$here/../studio/library-welcome.json" \
        --input "$here/../studio/inputs/library-welcome.json" \
        --call-limit 0 --max-nodes 6) || code=$?
    if [ "$code" -ne 2 ]; then
        printf '%s\n' "Expected a hold at review, got exit $code" >&2
        exit 1
    fi
    printf '%s\n' "$report" | python3 -B -c '
import json, sys
report = json.load(sys.stdin)
if (report["status"] != "waiting" or report["retained"] is not False or
        report["outputs"] != {} or report["callLimit"] != 0 or
        report["issues"] != [{"node": "review", "status": "waiting"}]):
    sys.exit("Unexpected review checkpoint")
print("Library welcome stopped for review")
'
    exit 0
fi
if [ "$#" -ne 0 ]; then
    printf '%s\n' 'Usage: sh check.sh [--gate]' >&2
    exit 1
fi
report=$(sh "$here/run.sh")
printf '%s\n' "$report" | python3 -c '
import json, sys
result = json.load(sys.stdin)
if (result["status"] != "completed" or result["callLimit"] != 0 or
        result["outputs"] != {"card": "FIELD NOTES \u00b7 Source length 11"}):
    sys.exit("Unexpected Cycle result")
print("Title workshop passed")
'
