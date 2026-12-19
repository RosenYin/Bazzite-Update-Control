#!/bin/bash
set -eu
cd -- "$(dirname -- "$0")"
exec ./bazzite-update-control.sh --gui
