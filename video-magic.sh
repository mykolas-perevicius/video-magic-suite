#!/usr/bin/env bash
set -eu
if [[ "${OS:-}" == Windows_NT ]]; then python_cmd=python; else python_cmd=python3; fi
exec "$python_cmd" "$(dirname -- "$0")/video-magic.py" --bash-compat "$@"
