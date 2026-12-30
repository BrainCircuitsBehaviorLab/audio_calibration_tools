#!/bin/bash
# Start spl_meter.py in touch mode (full screen) when the Raspberry Pi desktop starts,
# and add an "SPL meter" entry to the desktop menu and a shortcut on the desktop.
#
#   ./install_autostart.sh            install (uses ~/splenv/bin/python)
#   PYTHON=/path/to/python ./install_autostart.sh
#   ./install_autostart.sh --remove   undo
#
# Needs desktop auto-login (sudo raspi-config > System Options > Boot / Auto Login > Desktop Autologin).
set -e
DIR="$(cd "$(dirname "$0")" && pwd)"
PY="${PYTHON:-$HOME/splenv/bin/python}"
AUTO="$HOME/.config/autostart/spl_meter.desktop"
MENU="$HOME/.local/share/applications/spl_meter.desktop"
DESKTOP="$(xdg-user-dir DESKTOP 2>/dev/null || echo "$HOME/Desktop")"   # name depends on the language
ICON="$DESKTOP/spl_meter.desktop"

if [ "$1" = "--remove" ]; then
    rm -f "$AUTO" "$MENU" "$ICON"
    echo "Removed: spl_meter will no longer start automatically."
    exit 0
fi

if [ ! -x "$PY" ]; then
    echo "Python not found at $PY"
    echo "Install first (see README), or run:  PYTHON=/path/to/python $0"
    exit 1
fi

mkdir -p "$(dirname "$AUTO")" "$(dirname "$MENU")" "$DESKTOP"
cat > "$MENU" <<EOF
[Desktop Entry]
Type=Application
Name=SPL meter
Comment=Sound level meter (MCC USB-1608GX + measurement microphone)
Exec="$PY" "$DIR/spl_meter.py" --touch
Path=$DIR
Icon=audio-input-microphone
Terminal=false
Categories=Utility;
EOF
cp "$MENU" "$AUTO"
cp "$MENU" "$ICON"
# Open the desktop icon on double tap, without asking "Execute / Open"
# (same as File Manager > Edit > Preferences > General > "Don't ask options on launch executable file")
FM="$HOME/.config/libfm/libfm.conf"
mkdir -p "$(dirname "$FM")"
grep -q '^\[config\]' "$FM" 2>/dev/null || printf '[config]\n' >> "$FM"
awk '/^quick_exec=/{next} {print} /^\[config\]/{print "quick_exec=1"}' "$FM" > "$FM.tmp" && mv "$FM.tmp" "$FM"
echo "Installed. spl_meter will start in touch mode at the next login/reboot."
echo "  menu entry: $MENU"
echo "  autostart:  $AUTO"
echo "  shortcut:   $ICON"
echo "Undo with:    $0 --remove"
