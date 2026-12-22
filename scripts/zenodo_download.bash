#!/usr/bin/env bash
# Download ONE file from the published Zenodo record, or from its draft with -draft.
# Usage: ./zenodo_download.bash [-draft] <file> [output_dir]
# Needs ZENODO_TOKEN for drafts and restricted records (exported in ~/.zshrc).

ID=25463017   # <-- same ID as in zenodo_upload.bash

usage() {
    cat <<EOF
Download one file from Zenodo record $ID.

Usage: $(basename "$0") [-draft] <file> [output_dir]

Arguments:
  <file>        file name in the record, e.g. dvrk-004-001.zip (listed on the Zenodo record page)
  [output_dir]  where to save it (default: current folder)

Options:
  -draft        download from the unpublished draft instead of the published record
  -h, --help    show this help
EOF
}

kind=published
case "$1" in
    -h|--help) usage; exit 0 ;;
    -draft)    kind=draft; shift ;;
esac

name=$1
out_dir=${2:-.}
[ -z "$name" ] && { usage; exit 1; }
out="$out_dir/$name"
AUTH="Authorization: Bearer $ZENODO_TOKEN"

if [ $kind = draft ]; then
    URL="https://zenodo.org/api/records/$ID/draft/files/$name/content"
else
    URL="https://zenodo.org/api/records/$ID/files/$name/content"
fi

echo "Downloading $name from the $kind record $ID to $out ..."
# -L follow redirects, -C - resume if interrupted, --fail stop on errors
if curl -L -C - --fail --progress-bar -o "$out" -H "$AUTH" "$URL"; then
    echo "Done: $out ($(du -h "$out" | cut -f1)), md5 $(md5 -q "$out" 2>/dev/null || md5sum "$out" | cut -d' ' -f1)"
else
    echo "Download failed: $name (check the file name on the Zenodo record page)"
    exit 1
fi
