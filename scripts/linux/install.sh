#!/usr/bin/env bash
set -euo pipefail
SCRIPT_DIR="$(cd -- "$(dirname -- "$0")" && pwd)"
REPO_ROOT="$(cd -- "$SCRIPT_DIR/../.." && pwd)"

SKIP_DEPS=0
DRY_RUN=0
VERIFY_ONLY=0
for arg in "$@"; do
    case "$arg" in
        --skip-deps) SKIP_DEPS=1 ;;
        --dry-run)   DRY_RUN=1 ;;
        --verify)    VERIFY_ONLY=1 ;;
        -h|--help)
            echo "Usage: install.sh [--skip-deps] [--dry-run] [--verify]"
            exit 0
            ;;
        *)
            echo "Unknown option: $arg" >&2
            exit 1
            ;;
    esac
done

XDG_DATA_HOME="${XDG_DATA_HOME:-$HOME/.local/share}"
XDG_CONFIG_HOME="${XDG_CONFIG_HOME:-$HOME/.config}"
APP_BIN="$HOME/.local/bin/foldervault"
APP_LIB="$HOME/.local/lib/foldervault"
APP_DESKTOP="$XDG_DATA_HOME/applications/io.github.foldervault.FolderVault.desktop"
APP_ICON="$XDG_DATA_HOME/icons/hicolor/scalable/apps/foldervault.svg"
APP_ASSETS="$XDG_DATA_HOME/foldervault/assets"

has_manager() { command -v "$1" >/dev/null 2>&1; }

verify_install() {
    local passed=0
    local warned=0
    local failed=0
    local py_bin
    py_bin="$(command -v python3 || command -v python || true)"
    local bin_path="$APP_BIN"
    local lib_dir="$APP_LIB"

    pass() { printf '  [PASS] %s\n' "$1"; passed=$((passed + 1)); }
    warn() { printf '  [WARN] %s\n' "$1"; warned=$((warned + 1)); }
    fail() { printf '  [FAIL] %s\n' "$1"; failed=$((failed + 1)); }

    printf '\nVerifying FolderVault Linux installation...\n'

    # Core runtime dependencies
    if command -v gocryptfs >/dev/null 2>&1; then
        pass "gocryptfs found ($(command -v gocryptfs))"
    else
        fail "gocryptfs not found in PATH"
    fi

    if command -v fusermount3 >/dev/null 2>&1; then
        pass "fusermount3 found ($(command -v fusermount3))"
    elif command -v fusermount >/dev/null 2>&1; then
        pass "fusermount found ($(command -v fusermount))"
    else
        fail "Neither fusermount3 nor fusermount found in PATH"
    fi

    if [ -n "$py_bin" ]; then
        pass "Python found ($py_bin)"
        if "$py_bin" - <<'PY' >/dev/null 2>&1
import gi
gi.require_version('Gtk', '4.0')
from gi.repository import Gtk  # noqa: F401
PY
        then
            pass "GUI toolkit available (GTK4)"
        elif "$py_bin" -c 'import tkinter' >/dev/null 2>&1; then
            pass "GUI toolkit available (Tkinter fallback)"
        else
            fail "No GUI toolkit found (need GTK4 bindings or Tkinter)"
        fi
    else
        fail "Python 3 not found in PATH"
    fi

    if [ -e /dev/fuse ]; then
        pass "/dev/fuse is present"
    else
        warn "/dev/fuse not found (normal in unprivileged containers; required to mount vaults)"
    fi

    # Installed executable and package
    if [ -x "$bin_path" ]; then
        pass "Launcher executable installed ($bin_path)"
        if "$bin_path" --help >/dev/null 2>&1; then
            pass "CLI runs cleanly ($bin_path --help)"
        else
            fail "CLI failed ($bin_path --help)"
        fi
    else
        fail "Launcher missing or not executable ($bin_path)"
    fi

    local missing_pkg=()
    for rel in __init__.py __main__.py app.py backends.py core.py menu.py ui/__init__.py ui/theme.py ui/gtk.py ui/tk.py; do
        [ -f "$lib_dir/$rel" ] || missing_pkg+=("$rel")
    done
    if [ "${#missing_pkg[@]}" -eq 0 ]; then
        pass "Core package files present ($lib_dir)"
    else
        fail "Missing package files in $lib_dir: ${missing_pkg[*]}"
    fi

    # Desktop entry, icon, and dialog assets
    if [ -f "$APP_ICON" ]; then
        pass "Application icon installed ($APP_ICON)"
    else
        fail "Application icon missing ($APP_ICON)"
    fi

    local missing_assets=()
    for asset in foldervault.svg eye.svg; do
        [ -f "$APP_ASSETS/$asset" ] || missing_assets+=("$asset")
    done
    if [ "${#missing_assets[@]}" -eq 0 ]; then
        pass "Dialog assets installed ($APP_ASSETS)"
    else
        fail "Missing dialog assets in $APP_ASSETS: ${missing_assets[*]}"
    fi

    local desktop_file="$APP_DESKTOP"
    if [ -f "$desktop_file" ]; then
        pass "Desktop entry installed ($desktop_file)"
        if command -v desktop-file-validate >/dev/null 2>&1; then
            if desktop-file-validate "$desktop_file" >/dev/null 2>&1; then
                pass "Desktop entry passed desktop-file-validate"
            else
                warn "Desktop entry reported validation issues (run desktop-file-validate $desktop_file)"
            fi
        fi
    else
        fail "Desktop entry missing ($desktop_file)"
    fi

    # File-manager integrations
    if has_manager nautilus; then
        if [ -f "$XDG_DATA_HOME/nautilus-python/extensions/foldervault.py" ]; then
            pass "Nautilus extension installed"
        else
            fail "Nautilus extension missing"
        fi
    else
        printf '  [SKIP] Nautilus is not installed\n'
    fi

    local dolphin_file="$XDG_DATA_HOME/kio/servicemenus/foldervault.desktop"
    if has_manager dolphin; then
        if [ -f "$dolphin_file" ]; then
            pass "Dolphin service menu installed"
            if grep -q '__BIN__' "$dolphin_file"; then
                fail "Dolphin service menu contains unsubstituted __BIN__ placeholder"
            fi
        else
            fail "Dolphin service menu missing"
        fi
    else
        printf '  [SKIP] Dolphin is not installed\n'
    fi

    if has_manager nemo; then
        if [ -f "$XDG_DATA_HOME/nemo-python/extensions/foldervault.py" ]; then
            pass "Nemo extension installed"
        else
            fail "Nemo extension missing"
        fi
    else
        printf '  [SKIP] Nemo is not installed\n'
    fi

    if has_manager caja; then
        if [ -f "$XDG_DATA_HOME/caja-python/extensions/foldervault.py" ]; then
            pass "Caja extension installed"
        else
            fail "Caja extension missing"
        fi
    else
        printf '  [SKIP] Caja is not installed\n'
    fi

    if has_manager thunar; then
        if [ -f "$XDG_CONFIG_HOME/thunar/uca.xml" ] && grep -q 'foldervault-toggle' "$XDG_CONFIG_HOME/thunar/uca.xml"; then
            pass "Thunar custom action registered"
        else
            fail "Thunar custom action missing"
        fi
    else
        printf '  [SKIP] Thunar is not installed\n'
    fi

    case ":$PATH:" in
        *":$HOME/.local/bin:"*) pass "~/.local/bin is in current PATH" ;;
        *) warn "~/.local/bin is not in current PATH (open a new shell or reload your shell profile)" ;;
    esac

    printf 'Summary: %d passed, %d warnings, %d failed\n' "$passed" "$warned" "$failed"
    [ "$failed" -eq 0 ]
}

if [ "$VERIFY_ONLY" -eq 1 ]; then
    verify_install
    exit $?
fi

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
    from gi.repository import Gtk  # noqa: F401
except Exception:
    import tkinter  # fallback GUI
PY

BIN_PATH="$APP_BIN"
install -d "$HOME/.local/bin" "$(dirname "$APP_LIB")" "$XDG_DATA_HOME/applications"
stage_lib="${APP_LIB}.install-$$"
backup_lib="${APP_LIB}.previous-$$"
rm -rf -- "$stage_lib" "$backup_lib"
cp -r "$REPO_ROOT/foldervault" "$stage_lib"
find "$stage_lib" -type d -name '__pycache__' -exec rm -rf {} + 2>/dev/null || true
if [ -d "$APP_LIB" ]; then mv -- "$APP_LIB" "$backup_lib"; fi
if mv -- "$stage_lib" "$APP_LIB"; then
    rm -rf -- "$backup_lib"
else
    [ ! -d "$backup_lib" ] || mv -- "$backup_lib" "$APP_LIB"
    echo 'Could not activate the new package; restored the previous application files.' >&2
    exit 1
fi

cat > "$BIN_PATH" <<EOF
#!/usr/bin/env bash
export PYTHONPATH="\$HOME/.local/lib\${PYTHONPATH:+:\$PYTHONPATH}"
exec "$PYTHON_BIN" -m foldervault "\$@"
EOF
chmod +x "$BIN_PATH"

# Install scalable application icon and dialog SVG assets.
install -d "$(dirname "$APP_ICON")" "$APP_ASSETS"
rm -f -- "$APP_ASSETS/folderlock-logo-block.svg"
install -m 644 "$REPO_ROOT/assets/foldervault.svg" "$APP_ICON"
install -m 644 "$REPO_ROOT/assets/foldervault.svg" "$APP_ASSETS/foldervault.svg"
install -m 644 "$REPO_ROOT/assets/eye.svg" "$APP_ASSETS/eye.svg"
if command -v gtk-update-icon-cache >/dev/null 2>&1; then
    gtk-update-icon-cache -q -t -f "$XDG_DATA_HOME/icons/hicolor" >/dev/null 2>&1 || true
fi

# Remove legacy desktop filename if present so notifications match the app_id.
rm -f "$HOME/.local/share/applications/foldervault.desktop" "$XDG_DATA_HOME/applications/foldervault.desktop"
cat > "$APP_DESKTOP" <<EOF
[Desktop Entry]
Name=FolderVault
Comment=FolderVault - lock and unlock folders with gocryptfs
Exec="$BIN_PATH" toggle %f
Icon=foldervault
Terminal=false
Type=Application
Categories=Utility;Security;
StartupWMClass=io.github.foldervault.FolderVault
EOF

configured=()

# Nautilus (GNOME Files)
if has_manager nautilus; then
    install -d "$XDG_DATA_HOME/nautilus-python/extensions"
    install -m 644 "$REPO_ROOT/integrations/nautilus/foldervault.py" "$XDG_DATA_HOME/nautilus-python/extensions/foldervault.py"
    configured+=("Nautilus")
fi

# Dolphin (KDE Plasma 6 and legacy Plasma 5)
if has_manager dolphin; then
install -d "$XDG_DATA_HOME/kio/servicemenus"
"$PYTHON_BIN" - "$REPO_ROOT/integrations/dolphin/foldervault.desktop" "$XDG_DATA_HOME/kio/servicemenus/foldervault.desktop" "$BIN_PATH" <<'PY'
import sys
from pathlib import Path
src, dst, bin_path = map(Path, sys.argv[1:4])
text = src.read_text(encoding='utf-8').replace('__BIN__', str(bin_path))
dst.write_text(text, encoding='utf-8')
PY
chmod 755 "$XDG_DATA_HOME/kio/servicemenus/foldervault.desktop"
install -d "$XDG_DATA_HOME/kservices5/ServiceMenus"
install -m 755 "$XDG_DATA_HOME/kio/servicemenus/foldervault.desktop" "$XDG_DATA_HOME/kservices5/ServiceMenus/foldervault.desktop"
if command -v kbuildsycoca6 >/dev/null 2>&1; then
    kbuildsycoca6 --noincremental >/dev/null 2>&1 || true
elif command -v kbuildsycoca5 >/dev/null 2>&1; then
    kbuildsycoca5 --noincremental >/dev/null 2>&1 || true
fi
configured+=("Dolphin")
fi

# Nemo (Cinnamon)
if has_manager nemo; then
    install -d "$XDG_DATA_HOME/nemo-python/extensions"
    install -m 644 "$REPO_ROOT/integrations/nemo/foldervault.py" "$XDG_DATA_HOME/nemo-python/extensions/foldervault.py"
    configured+=("Nemo")
fi

# Caja (MATE)
if has_manager caja; then
    install -d "$XDG_DATA_HOME/caja-python/extensions"
    install -m 644 "$REPO_ROOT/integrations/caja/foldervault.py" "$XDG_DATA_HOME/caja-python/extensions/foldervault.py"
    configured+=("Caja")
fi

# Thunar (XFCE)
if has_manager thunar; then
    "$PYTHON_BIN" "$REPO_ROOT/integrations/thunar/install_action.py" "$BIN_PATH"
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

if [ "${#configured[@]}" -gt 0 ]; then
    printf '\nInstalled FolderVault for: %s\n' "${configured[*]}"
else
    printf '\nInstalled FolderVault CLI/GUI (no supported file managers detected).\n'
fi
printf 'Restart your file manager to load the menu:\n'
printf '  Nautilus: nautilus -q\n'
printf '  Dolphin:  reopen Dolphin\n'
printf '  Nemo:     nemo -q\n'
printf '  Caja:     caja -q\n'
printf '  Thunar:   thunar -q\n'

verify_install
