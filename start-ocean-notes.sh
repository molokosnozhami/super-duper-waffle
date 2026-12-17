#!/usr/bin/env bash
set -eu
cd -- "$(dirname -- "$0")"
if [[ ${1-} == --2d ]]; then
    shift
    exec python3 ocean_notes/main.py "$@"
fi
python=python3
if [[ -x .venv/bin/python ]]; then
    python=.venv/bin/python
fi
# Prefer XWayland for the embedded GL view where an X display is available.
if [[ -n ${DISPLAY-} && -z ${QT_QPA_PLATFORM-} ]]; then
    export QT_QPA_PLATFORM=xcb
fi
if "$python" -B ocean_notes/lagoon.py "$@"; then
    exit 0
else
    code=$?
fi
if "$python" -B ocean_notes/lagoon.py "$@"; then
    exit 0
else
    code=$?
fi
if [[ $code == 75 || $code == 1 && $python != python3 ]]; then
    printf '%s\n' '3D is unavailable; opening the 2D map.' >&2
    exec python3 ocean_notes/main.py "$@"
fi
exit "$code"
