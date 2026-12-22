#!/usr/bin/env bash
# Download all recordings below, one by one, with zenodo_download.bash.
# Usage: ./zenodo_batch_download.bash [-draft] [output_dir]

DIR=$(dirname "$0")

FILES=(
    ambf-001-001.zip
    ambf-002-001.zip
    ambf-004-001.zip
    ambf-007-001.zip
    dvrk-001-001.zip
    dvrk-001-002.zip
    dvrk-002-001.zip
    dvrk-003-001.zip
    dvrk-004-001.zip
    dvrk-005-001.zip
    dvrk-006-001.zip
    dvrk-008-001.zip
    dvrk-009-001.zip
    dvrk-017-001.zip
    dvrk-018-001.zip
    dvrk-019-001.zip
    dvrk-020-001.zip
    dvrk-021-001.zip
)

flag=""
if [ "$1" = "-draft" ]; then flag=-draft; shift; fi
out_dir=${1:-.}

for f in "${FILES[@]}"; do
    "$DIR/zenodo_download.bash" $flag "$f" "$out_dir"
done
