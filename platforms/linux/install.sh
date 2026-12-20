#!/usr/bin/env bash
set -euo pipefail
SCRIPT_DIR="$(cd -- "$(dirname -- "$0")" && pwd)"
REPO_ROOT="$(cd -- "$SCRIPT_DIR/../.." && pwd)"

SKIP_DEPS=0
DRY_RUN=0
for arg in "$@"; do
    case "$arg" in
        --skip-deps) SKIP_DEPS=1 ;;
        --dry-run)   DRY_RUN=1 ;;
        -h|--help)
            echo "Usage: install.sh [--skip-deps] [--dry-run]"
            exit 0
            ;;
        *)
            echo "Unknown option: $arg" >&2
            exit 1
            ;;
    esac
done

if [ "$SKIP_DEPS" -eq 0 ]; then
    deps_args=()
    [ "$DRY_RUN" -eq 1 ] && deps_args+=("--dry-run")
    bash "$SCRIPT_DIR/install_deps.sh" "${deps_args[@]}"
fi

if [ "$DRY_RUN" -eq 1 ]; then
    echo "[dry-run] Would install FolderVault to $HOME/.local/lib/foldervault and configure detected file managers."
    exit 0
fi

command -v gocryptfs >/dev/null || { echo 'gocryptfs is missing after dependency setup.'; exit 1; }
PYTHON_BIN="$(command -v python3 || command -v python || true)"
[ -n "$PYTHON_BIN" ] || { echo 'Python 3 is required.'; exit 1; }

"$PYTHON_BIN" - <<'PY' || { echo 'GTK4 bindings or Tkinter are required.'; exit 1; }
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

# Ensure ~/.local/bin is on PATH for login shells if missing.
case ":$PATH:" in
    *":$HOME/.local/bin:"*) ;;
    *)
        for rc in "$HOME/.profile" "$HOME/.bashrc" "$HOME/.zshrc"; do
            if [ -f "$rc" ] && ! grep -q '\.local/bin' "$rc"; then
                printf '\n# Added by FolderVault installer\nexport PATH="$HOME/.local/bin:$PATH"\n' >> "$rc"
                printf 'Added ~/.local/bin to PATH in %s\n' "$rc"
            fi
        done
        ;;
esac

printf '\nInstalled FolderVault for: %s\n' "${configured[*]}"
printf 'Restart your file manager to load the menu:\n'
printf '  Nautilus: nautilus -q\n'
printf '  Dolphin:  reopen Dolphin\n'
printf '  Nemo:     nemo -q\n'
printf '  Caja:     caja -q\n'
printf '  Thunar:   thunar -q\n'
