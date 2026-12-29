#!/bin/bash
# Full installation of the meter Pi: system update, MCC library, Python packages,
# desktop auto-login, no screen blanking and autostart of spl_meter.py.
#
#   ./install.sh                 (as your normal user, NOT with sudo; needs internet)
#
# Safe to run again (e.g. after "git pull"). Reboot when it finishes.
set -euo pipefail

ULDAQ=1.2.2
DIR="$(cd "$(dirname "$0")" && pwd)"
VENV="$HOME/splenv"             # install_autostart.sh uses this one

step() { printf '\n=== %s ===\n' "$*"; }
die()  { printf 'ERROR: %s\n' "$*" >&2; exit 1; }
apt_get(){ sudo env DEBIAN_FRONTEND=noninteractive apt-get -y \
             -o Dpkg::Options::=--force-confdef -o Dpkg::Options::=--force-confold "$@"; }
trap 'echo "ERROR: installation stopped at line $LINENO. Fix the problem and run ./install.sh again." >&2' ERR

[ "$(id -u)" -ne 0 ] || die "run it as your normal user, without sudo."
command -v apt-get >/dev/null || die "this script is for Raspberry Pi OS (run it on the Pi)."

step "1/5 Updating the system"
apt_get update
apt_get full-upgrade

step "2/5 Installing system packages"
apt_get install gcc g++ make libusb-1.0-0-dev wget bzip2 \
    python3-venv python3-tk python3-numpy python3-scipy python3-matplotlib python3-pil.imagetk

step "3/5 MCC library (libuldaq $ULDAQ)"
if [ -e /usr/local/lib/libuldaq.so ]; then
    echo "Already installed."
else
    BUILD="$(mktemp -d)"
    wget -O "$BUILD/libuldaq.tar.bz2" \
        "https://github.com/mccdaq/uldaq/releases/download/v$ULDAQ/libuldaq-$ULDAQ.tar.bz2"
    tar -xjf "$BUILD/libuldaq.tar.bz2" -C "$BUILD"
    (cd "$BUILD/libuldaq-$ULDAQ" && ./configure && make -j"$(nproc)" && sudo make install)
    rm -rf "$BUILD" 2>/dev/null || sudo rm -rf "$BUILD"
fi
sudo ldconfig

step "4/5 Python environment ($VENV)"
[ -x "$VENV/bin/python" ] || python3 -m venv --system-site-packages "$VENV"
"$VENV/bin/pip" install uldaq
"$VENV/bin/python" -c "import uldaq, numpy, scipy, matplotlib, tkinter; from PIL import ImageTk"

step "5/5 Start automatically at boot"
if command -v raspi-config >/dev/null; then
    [ -e /etc/init.d/lightdm ] || die "no desktop found: install Raspberry Pi OS with desktop, not Lite."
    sudo raspi-config nonint do_boot_behaviour B4     # desktop with auto-login
    sudo raspi-config nonint do_blanking 1            # 1 = screen blanking off
else
    echo "raspi-config not found: enable desktop auto-login yourself."
fi
"$DIR/install_autostart.sh"

step "Done"
echo "1. Unplug and plug the USB-1608GX again if it was connected."
echo "2. Reboot:  sudo reboot"
