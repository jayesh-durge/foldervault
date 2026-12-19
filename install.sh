#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd -- "$(dirname -- "$0")" && pwd)"
command -v gocryptfs >/dev/null || { echo 'Install gocryptfs first: sudo pacman -S gocryptfs'; exit 1; }
command -v python >/dev/null || exit 1
python - <<'PY' || { echo 'GTK4 Python bindings missing. Install: sudo pacman -S python-gobject gtk4'; exit 1; }
import gi
gi.require_version('Gtk','4.0')
PY
install -d "$HOME/.local/bin" "$HOME/.local/lib/foldervault" "$HOME/.local/share/nautilus-python/extensions" "$HOME/.local/share/applications"
rm -rf "$HOME/.local/lib/foldervault"
cp -r "$ROOT/foldervault" "$HOME/.local/lib/foldervault"
cat > "$HOME/.local/bin/foldervault" <<'EOF'
#!/usr/bin/env bash
export PYTHONPATH="$HOME/.local/lib${PYTHONPATH:+:$PYTHONPATH}"
exec python -m foldervault.app "$@"
EOF
chmod +x "$HOME/.local/bin/foldervault"
install -m 644 "$ROOT/nautilus-extension/foldervault.py" "$HOME/.local/share/nautilus-python/extensions/foldervault.py"
cat > "$HOME/.local/share/applications/foldervault.desktop" <<EOF
[Desktop Entry]
Name=FolderVault
Comment=FolderVault 0.1.6 - encrypt and unlock folders with gocryptfs
Exec=$HOME/.local/bin/foldervault encrypt %f
Icon=security-high
Terminal=false
Type=Application
Categories=Utility;Security;
StartupWMClass=io.github.foldervault.FolderVault
EOF
printf '\nInstalled FolderVault. Ensure ~/.local/bin is in PATH. Restart Nautilus with: nautilus -q\n'
printf 'Then reopen Nautilus. Right-click a folder to use FolderVault.\n'
