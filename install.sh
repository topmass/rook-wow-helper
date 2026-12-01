#!/bin/sh
# Install Rook WoW Helper as a Rook user plugin, or remove it with --uninstall.
# Usage: ./install.sh [--uninstall]
# ROOK_RELAY names Rook's relay.py when Rook is not in its default place. The plugin never touches the game here:
# add-ons go into the game only through wowhelp-setup, after the player says yes.
set -eu

ID=rook-wow-helper
HERE=$(cd "$(dirname "$0")" && pwd)
CONFIG=${XDG_CONFIG_HOME:-$HOME/.config}
TARGET="$CONFIG/rook/plugins/$ID"
RELAY_PY=${ROOK_RELAY:-${XDG_DATA_HOME:-$HOME/.local/share}/rook/live/desktop/relay.py}
PYTHON=/usr/bin/python
[ -x "$PYTHON" ] || PYTHON=$(command -v python3)

if [ "${1:-}" = "--uninstall" ]; then
	if [ -d "$TARGET" ]; then
		rm -r "$TARGET"
	fi
	NOTEBOOK="${XDG_STATE_HOME:-$HOME/.local/state}/rook/plugins/$ID"  # What Rook noted and was told about each character.
	if [ -d "$NOTEBOOK" ]; then
		rm -r "$NOTEBOOK"
	fi
	# Drop its on or off choice from Rook's settings, so nothing of it is left.
	"$PYTHON" - "$CONFIG/rook/settings.json" "$ID" <<'EOF'
import json, os, sys
path, pid = sys.argv[1], sys.argv[2]
try:
    with open(path) as handle:
        data = json.load(handle)
except (FileNotFoundError, ValueError):  # No settings, or settings Rook itself would not read.
    sys.exit(0)
if isinstance(data, dict) and isinstance(data.get("plugins"), dict) and data["plugins"].pop(pid, None) is not None:
    if not data["plugins"]:
        del data["plugins"]
    temp = f"{path}.{os.getpid()}.tmp"
    with open(os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as out:
        json.dump(data, out, indent=2)
        out.write("\n")
    os.replace(temp, path)
EOF
	echo "Removed Rook WoW Helper. Rook drops it at its next start."
	exit 0
fi

if [ ! -f "$RELAY_PY" ]; then
	echo "Rook's relay.py is not at $RELAY_PY. Set ROOK_RELAY to it." >&2
	exit 1
fi

mkdir -p "$CONFIG/rook/plugins"
STAGE=$(mktemp -d "$CONFIG/rook/plugins/.$ID.XXXXXX")
trap 'rm -r "$STAGE"' EXIT
cp -R "$HERE/plugin/." "$STAGE/"
find "$STAGE" -name __pycache__ -type d -prune -exec rm -r {} +
# Rook fills in the skill's path to relay.py at each start. An older Rook gives a user plugin's skill its raw
# text, so for it the skill names relay.py by the full path it has now.
if ! grep -q "_rendered_skills" "$(dirname "$RELAY_PY")/harness.py" 2>/dev/null; then
	SKILL="$STAGE/skills/wow-helper/SKILL.md"
	sed "s|⟦python⟧ \${CLAUDE_PLUGIN_ROOT}/../desktop/relay.py|$PYTHON $RELAY_PY|g" "$SKILL" >"$SKILL.new"
	mv "$SKILL.new" "$SKILL"
fi
if [ -d "$TARGET" ]; then
	rm -r "$TARGET"
fi
mv "$STAGE" "$TARGET"
trap - EXIT
"$PYTHON" "$RELAY_PY" plugin enable "$ID"
