#!/bin/sh
# SwitchRecomp - Copyright 2026 MZ Labs
# Licensed under the GNU Affero General Public License v3.0; see LICENSE.txt and NOTICE.txt.
set -eu
root=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
if [ "${1:-}" = "--setup" ]; then
  shift
  exec python3 -u "$root/launcher/setup_game.py" "$@"
fi
exec python3 "$root/launcher/gui.py" "$@"
