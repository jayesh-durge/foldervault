#!/usr/bin/env bash
set -euo pipefail
SCRIPT_DIR="$(cd -- "$(dirname -- "$0")" && pwd)"
REPO_ROOT="$(cd -- "$SCRIPT_DIR/../.." && pwd)"

command -v gocryptfs >/dev/null || { echo 'Install gocryptfs first (e.g., sudo pacman -S gocryptfs / sudo apt install gocryptfs)'; exit 1; }
PYTHON_BIN="$(command -v python3 || command -v python || true)"
[ -n "$PYTHON_BIN" ] || { echo 'Python 3 is required.'; exit 1; }

"$PYTHON_BIN" - <<'PY' || { echo 'Install GTK4 bindings (python-gobject gtk4) or Tkinter (python-tk / tk).'; exit 1; }
try:
    import gi
    gi.require_version('Gtk', '4.0')
except Exception:
    import tkinter  # fallback GUI
PY

BIN_PATH="$HOME/.local/bin/foldervault"
install -d "$HOME/.local/bin" "$HOME/.local/lib/foldervault" "$HOME/.local/share/applications"
rm -rf "$HOME/.local/lib/foldervault"
cp -r "$REPO_ROOT/foldervault" "$HOME/.local/lib/foldervault"

cat > "$BIN_PATH" <<EOF
#!/usr/bin/env bash
export PYTHONPATH="\$HOME/.local/lib\${PYTHONPATH:+:\$PYTHONPATH}"
exec "$PYTHON_BIN" -m foldervault.app "\$@"
EOF
chmod +x "$BIN_PATH"

cat > "$HOME/.local/share/applications/foldervault.desktop" <<EOF
[Desktop Entry]
Name=FolderVault
Comment=FolderVault - encrypt, unlock, and lock folders with gocryptfs
Exec="$BIN_PATH" toggle %f
Icon=security-high
Terminal=false
Type=Application
Categories=Utility;Security;
StartupWMClass=io.github.foldervault.FolderVault
EOF

configured=()

# Nautilus (GNOME Files)
install -d "$HOME/.local/share/nautilus-python/extensions"
install -m 644 "$REPO_ROOT/file-managers/nautilus/foldervault.py" "$HOME/.local/share/nautilus-python/extensions/foldervault.py"
configured+=("Nautilus")

# Dolphin (KDE Plasma 6 and legacy Plasma 5)
install -d "$HOME/.local/share/kio/servicemenus"
sed "s|__BIN__|$BIN_PATH|g" "$REPO_ROOT/file-managers/dolphin/foldervault.desktop" > "$HOME/.local/share/kio/servicemenus/foldervault.desktop"
chmod 755 "$HOME/.local/share/kio/servicemenus/foldervault.desktop"
if [ -d "$HOME/.local/share/kservices5" ] || command -v dolphin >/dev/null 2>&1; then
    install -d "$HOME/.local/share/kservices5/ServiceMenus"
    install -m 755 "$HOME/.local/share/kio/servicemenus/foldervault.desktop" "$HOME/.local/share/kservices5/ServiceMenus/foldervault.desktop"
fi
configured+=("Dolphin")

# Nemo (Cinnamon)
if command -v nemo >/dev/null 2>&1 || [ -d "$HOME/.local/share/nemo-python" ]; then
    install -d "$HOME/.local/share/nemo-python/extensions"
    install -m 644 "$REPO_ROOT/file-managers/nemo/foldervault.py" "$HOME/.local/share/nemo-python/extensions/foldervault.py"
    configured+=("Nemo")
fi

# Caja (MATE)
if command -v caja >/dev/null 2>&1 || [ -d "$HOME/.local/share/caja-python" ]; then
    install -d "$HOME/.local/share/caja-python/extensions"
    install -m 644 "$REPO_ROOT/file-managers/caja/foldervault.py" "$HOME/.local/share/caja-python/extensions/foldervault.py"
    configured+=("Caja")
fi

# Thunar (XFCE)
if command -v thunar >/dev/null 2>&1 || [ -f "$HOME/.config/thunar/uca.xml" ]; then
    "$PYTHON_BIN" "$REPO_ROOT/file-managers/thunar/install_action.py" "$BIN_PATH"
    configured+=("Thunar")
fi

printf '\nInstalled FolderVault for: %s\n' "${configured[*]}"
printf 'Ensure ~/.local/bin is in PATH. Restart your file manager to load the menu:\n'
printf '  Nautilus: nautilus -q\n'
printf '  Dolphin:  reopen Dolphin\n'
printf '  Nemo:     nemo -q\n'
printf '  Caja:     caja -q\n'
printf '  Thunar:   thunar -q\n'
