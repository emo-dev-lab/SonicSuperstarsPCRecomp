#!/bin/sh
# SwitchRecomp - Copyright 2026 MZ Labs
# Licensed under the GNU Affero General Public License v3.0; see LICENSE.txt and NOTICE.txt.
set -eu
root=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
if [ -x "$root/python/bin/python3" ] && "$root/python/bin/python3" -c 'import tkinter' >/dev/null 2>&1; then
  exec "$root/python/bin/python3" "$root/tools/release_manager.py"
fi
exec python3 "$root/tools/release_manager.py"
