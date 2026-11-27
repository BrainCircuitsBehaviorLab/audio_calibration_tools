#!/bin/bash
# Start spl_meter.py in touch mode (full screen) when the Raspberry Pi desktop starts,
# and add an "SPL meter" entry to the desktop menu.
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

if [ "$1" = "--remove" ]; then
    rm -f "$AUTO" "$MENU"
    echo "Removed: spl_meter will no longer start automatically."
    exit 0
fi

if [ ! -x "$PY" ]; then
    echo "Python not found at $PY"
    echo "Install first (see README), or run:  PYTHON=/path/to/python $0"
    exit 1
fi

mkdir -p "$(dirname "$AUTO")" "$(dirname "$MENU")"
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
echo "Installed. spl_meter will start in touch mode at the next login/reboot."
echo "  menu entry: $MENU"
echo "  autostart:  $AUTO"
echo "Undo with:    $0 --remove"
