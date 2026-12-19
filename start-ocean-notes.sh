#!/usr/bin/env bash
set -eu
cd -- "$(dirname -- "$0")"

python=python3
if [[ -x .venv/bin/python ]]; then
    python=.venv/bin/python
fi

if [[ ${1-} == --2d ]]; then
    printf '%s\n' 'Режим --2d удалён. Запускайте Ocean Notes без этого параметра.' >&2
    exit 2
fi

# Use XWayland if available; respect an explicit Qt platform choice.
if [[ -n ${DISPLAY-} && -z ${QT_QPA_PLATFORM-} ]]; then
    export QT_QPA_PLATFORM=xcb
fi
exec "$python" -B lagoon.py "$@"
