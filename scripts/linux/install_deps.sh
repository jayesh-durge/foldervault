#!/usr/bin/env bash
set -euo pipefail

DRY_RUN=0
for arg in "$@"; do
    case "$arg" in
        --dry-run) DRY_RUN=1 ;;
        -h|--help)
            echo "Usage: install_deps.sh [--dry-run]"
            exit 0
            ;;
        *)
            echo "Unknown option: $arg" >&2
            exit 1
            ;;
    esac
done

SUDO=""
if [ "$(id -u)" -ne 0 ]; then
    if command -v sudo >/dev/null 2>&1; then
        SUDO="sudo"
    elif [ "$DRY_RUN" -eq 0 ]; then
        echo "Error: root privileges or sudo are required to install system packages." >&2
        exit 1
    fi
fi

detect_pm() {
    for pm in pacman apt-get dnf zypper xbps-install apk; do
        if command -v "$pm" >/dev/null 2>&1; then
            echo "$pm"
            return 0
        fi
    done
    return 1
}

has_python() {
    command -v python3 >/dev/null 2>&1 || command -v python >/dev/null 2>&1
}

has_fusermount() {
    command -v fusermount3 >/dev/null 2>&1 || command -v fusermount >/dev/null 2>&1
}

has_gui_toolkit() {
    local py
    py="$(command -v python3 || command -v python || true)"
    [ -n "$py" ] || return 1
    "$py" - <<'PY' >/dev/null 2>&1
try:
    import gi
    gi.require_version('Gtk', '4.0')
    from gi.repository import Gtk  # noqa: F401
except Exception:
    import tkinter
PY
}

has_nautilus_python() {
    local py
    py="$(command -v python3 || command -v python || true)"
    [ -n "$py" ] || return 1
    "$py" -c "import gi; gi.require_version('Nautilus', '4.0')" >/dev/null 2>&1 \
        || "$py" -c "import gi; gi.require_version('Nautilus', '3.0')" >/dev/null 2>&1 \
        || [ -f /usr/lib/nautilus/extensions-4/libnautilus-python.so ] \
        || [ -f /usr/lib/nautilus/extensions-3.0/libnautilus-python.so ] \
        || [ -f /usr/lib/x86_64-linux-gnu/nautilus/extensions-4/libnautilus-python.so ] \
        || [ -f /usr/lib64/nautilus/extensions-4/libnautilus-python.so ]
}

has_nemo_python() {
    local py
    py="$(command -v python3 || command -v python || true)"
    [ -n "$py" ] && "$py" -c "import gi; gi.require_version('Nemo', '3.0')" >/dev/null 2>&1 \
        || [ -f /usr/lib/nemo/extensions-3.0/libnemo-python.so ] \
        || [ -f /usr/lib/x86_64-linux-gnu/nemo/extensions-3.0/libnemo-python.so ] \
        || [ -f /usr/lib64/nemo/extensions-3.0/libnemo-python.so ]
}

has_caja_python() {
    local py
    py="$(command -v python3 || command -v python || true)"
    [ -n "$py" ] && "$py" -c "import gi; gi.require_version('Caja', '2.0')" >/dev/null 2>&1 \
        || [ -f /usr/lib/caja/extensions-2.0/libcaja-python.so ] \
        || [ -f /usr/lib/x86_64-linux-gnu/caja/extensions-2.0/libcaja-python.so ] \
        || [ -f /usr/lib64/caja/extensions-2.0/libcaja-python.so ]
}

PM="$(detect_pm || true)"
if [ -z "$PM" ]; then
    echo "No supported package manager found (pacman, apt-get, dnf, zypper, xbps-install, apk)." >&2
    echo "Install manually: gocryptfs, fuse3, python3, and GTK4 bindings (or tkinter)." >&2
    exit 1
fi

pkgs=()
add_pkg() {
    local p="$1"
    [ -n "$p" ] || return 0
    for existing in "${pkgs[@]:-}"; do
        [ "$existing" = "$p" ] && return 0
    done
    pkgs+=("$p")
}

# Core runtime dependencies
if ! command -v gocryptfs >/dev/null 2>&1; then
    add_pkg "gocryptfs"
fi
if ! has_fusermount; then
    add_pkg "fuse3"
fi
if ! has_python; then
    case "$PM" in
        pacman) add_pkg "python" ;;
        *)      add_pkg "python3" ;;
    esac
fi

# GUI bindings (GTK4 preferred; Tkinter accepted if already installed)
if ! has_gui_toolkit; then
    case "$PM" in
        pacman)       add_pkg "python-gobject"; add_pkg "gtk4" ;;
        apt-get)      add_pkg "python3-gi"; add_pkg "gir1.2-gtk-4.0" ;;
        dnf)          add_pkg "python3-gobject"; add_pkg "gtk4" ;;
        zypper)       add_pkg "python3-gobject"; add_pkg "typelib-1_0-Gtk-4_0" ;;
        xbps-install) add_pkg "python3-gobject"; add_pkg "gtk4" ;;
        apk)          add_pkg "py3-gobject3"; add_pkg "gtk4.0" ;;
    esac
fi

# File-manager Python bindings (only for detected file managers)
if command -v nautilus >/dev/null 2>&1 && ! has_nautilus_python; then
    case "$PM" in
        pacman|dnf|xbps-install) add_pkg "nautilus-python" ;;
        apt-get|zypper)          add_pkg "python3-nautilus" ;;
    esac
fi
if command -v nemo >/dev/null 2>&1 && ! has_nemo_python; then
    case "$PM" in
        pacman|dnf) add_pkg "nemo-python" ;;
        apt-get)    add_pkg "python3-nemo" ;;
    esac
fi
if command -v caja >/dev/null 2>&1 && ! has_caja_python; then
    case "$PM" in
        pacman)      add_pkg "caja-python" ;;
        apt-get|dnf) add_pkg "python3-caja" ;;
    esac
fi

if [ "${#pkgs[@]}" -eq 0 ]; then
    echo "All required Linux dependencies are already installed."
    exit 0
fi

echo "Detected package manager: $PM"
echo "Packages to install: ${pkgs[*]}"

case "$PM" in
    pacman)
        cmd=($SUDO pacman -S --needed --noconfirm "${pkgs[@]}")
        ;;
    apt-get)
        update_cmd=($SUDO apt-get update -qq)
        cmd=($SUDO apt-get install -y "${pkgs[@]}")
        ;;
    dnf)
        cmd=($SUDO dnf install -y "${pkgs[@]}")
        ;;
    zypper)
        cmd=($SUDO zypper --non-interactive install "${pkgs[@]}")
        ;;
    xbps-install)
        cmd=($SUDO xbps-install -Sy "${pkgs[@]}")
        ;;
    apk)
        cmd=($SUDO apk add --no-cache "${pkgs[@]}")
        ;;
esac

if [ "$DRY_RUN" -eq 1 ]; then
    if [ -n "${update_cmd+x}" ]; then
        echo "[dry-run] ${update_cmd[*]}"
    fi
    echo "[dry-run] ${cmd[*]}"
    exit 0
fi

if [ -n "${update_cmd+x}" ]; then
    "${update_cmd[@]}"
fi
"${cmd[@]}"

# Verify core requirements after install
command -v gocryptfs >/dev/null 2>&1 || { echo "Error: gocryptfs is still missing after installation." >&2; exit 1; }
has_fusermount || { echo "Error: fusermount3/fusermount is still missing after installation." >&2; exit 1; }
has_python || { echo "Error: Python 3 is still missing after installation." >&2; exit 1; }

if ! has_gui_toolkit; then
    echo "GTK4 bindings unavailable; attempting Tkinter fallback..."
    case "$PM" in
        pacman)       $SUDO pacman -S --needed --noconfirm tk ;;
        apt-get)      $SUDO apt-get install -y python3-tk ;;
        dnf)          $SUDO dnf install -y python3-tkinter ;;
        zypper)       $SUDO zypper --non-interactive install python3-tk ;;
        xbps-install) $SUDO xbps-install -Sy python3-tkinter ;;
        apk)          $SUDO apk add --no-cache python3-tkinter ;;
    esac
fi

echo "Dependencies installed successfully."
