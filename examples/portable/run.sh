#!/bin/sh
# Use the example input, a JSON file, or - for standard input.
set -eu
if [ "$#" -gt 1 ] || { [ "$#" -eq 1 ] && [ -z "$1" ]; }; then
    printf '%s\n' 'Usage: sh run.sh [inputs.json | -]' >&2
    exit 1
fi
here=$(CDPATH='' cd -P "$(dirname "$0")" && pwd)
exec python3 -B "$here/../../studio/cli.py" run --json \
    --graph "$here/title.json" --input="${1-$here/inputs.json}" \
    --max-nodes 8 --call-limit 0
