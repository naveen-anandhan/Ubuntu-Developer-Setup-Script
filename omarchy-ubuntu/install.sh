#!/usr/bin/env bash
set -euo pipefail

SRC_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
APP_DIR="$HOME/.local/share/omarchy-ubuntu"
BIN_DIR="$HOME/.local/bin"
EXT_DIR="$HOME/.local/share/gnome-shell/extensions/omarchy-wallpaper@local"
CONFIG_DIR="$HOME/.config/omarchy"
DESKTOP_DIR="$HOME/.local/share/applications"

echo "==> Installing Omarchy Themes & Live Wallpaper for Ubuntu..."
mkdir -p "$APP_DIR" "$BIN_DIR" "$EXT_DIR" "$CONFIG_DIR/themes" "$CONFIG_DIR/backgrounds" "$CONFIG_DIR/current/theme" "$DESKTOP_DIR"

# Copy Python app files
cp -f "$SRC_DIR/themes_data.py" "$SRC_DIR/omarchy_core.py" "$SRC_DIR/omarchy-cli.py" \
      "$SRC_DIR/omarchy-video-player.py" "$SRC_DIR/omarchy-settings.py" "$SRC_DIR/generate_assets.py" "$APP_DIR/"
chmod +x "$APP_DIR/omarchy-cli.py" "$APP_DIR/omarchy-video-player.py" "$APP_DIR/omarchy-settings.py" "$APP_DIR/generate_assets.py"

# Install CLI wrappers in ~/.local/bin
ln -sf "$APP_DIR/omarchy-cli.py" "$BIN_DIR/omarchy-theme"
ln -sf "$APP_DIR/omarchy-cli.py" "$BIN_DIR/omarchy-bg"
ln -sf "$APP_DIR/omarchy-settings.py" "$BIN_DIR/omarchy-settings"

# Copy pre-generated assets if present; otherwise generate directly into ~/.config/omarchy
if [[ -d "$SRC_DIR/assets/themes" && -d "$SRC_DIR/assets/backgrounds" ]]; then
    cp -r --update=none "$SRC_DIR/assets/themes/"* "$CONFIG_DIR/themes/"
    for d in "$SRC_DIR/assets/backgrounds/"*; do
        name="$(basename "$d")"
        mkdir -p "$CONFIG_DIR/backgrounds/$name/intros" "$CONFIG_DIR/backgrounds/$name/loops"
        cp -r --update=none "$d/"* "$CONFIG_DIR/backgrounds/$name/"
    done
else
    echo "    [gen] Generating 16 themed 1080p wallpapers & 10 live looping MP4 videos..."
    python3 "$APP_DIR/generate_assets.py"
fi

# Install GNOME Shell 50 extension & compile GSettings schema
rm -rf "$EXT_DIR"
mkdir -p "$EXT_DIR"
cp -r "$SRC_DIR/extension/"* "$EXT_DIR/"
glib-compile-schemas "$EXT_DIR/schemas"

# Install desktop launcher
sed "s|Exec=omarchy-settings|Exec=$BIN_DIR/omarchy-settings|" "$SRC_DIR/omarchy-settings.desktop" > "$DESKTOP_DIR/omarchy-settings.desktop"
update-desktop-database "$DESKTOP_DIR" >/dev/null 2>&1 || true

# Initialize default theme (Tokyo Night with live video wallpaper)
python3 -c "import sys; sys.path.insert(0, '$APP_DIR'); from omarchy_core import apply_theme, load_state; s = load_state(); apply_theme(s.get('theme') or 'tokyo-night')"

# Enable GNOME Shell extension now (if session DBus is active) AND ensure it
# auto-enables automatically on the next login/reboot with zero manual steps.
if gnome-extensions enable omarchy-wallpaper@local >/dev/null 2>&1; then
    echo "    [ok] GNOME Shell extension enabled!"
else
    # Persist into dconf enabled-extensions directly when gsettings is available
    if command -v gsettings >/dev/null 2>&1 && command -v python3 >/dev/null 2>&1; then
        python3 - <<'PYEOF' || true
import ast, subprocess
try:
    cur = subprocess.check_output(
        ["gsettings", "get", "org.gnome.shell", "enabled-extensions"],
        text=True,
        stderr=subprocess.DEVNULL,
    ).strip()
    if cur.startswith("@as"):
        exts = []
    else:
        exts = list(ast.literal_eval(cur))
    if "omarchy-wallpaper@local" not in exts:
        exts.append("omarchy-wallpaper@local")
        val = "[" + ", ".join(repr(e) for e in exts) + "]"
        subprocess.run(
            ["gsettings", "set", "org.gnome.shell", "enabled-extensions", val],
            check=False,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
except Exception:
    pass
PYEOF
    fi

    # One-shot autostart safety net: enables on first login after reboot, then deletes itself
    mkdir -p "$HOME/.config/autostart"
    cat > "$HOME/.config/autostart/omarchy-enable-extension.desktop" <<'AUTOEOF'
[Desktop Entry]
Type=Application
Name=Enable Omarchy Live Wallpaper Extension
Exec=sh -c 'sleep 3 && gnome-extensions enable omarchy-wallpaper@local && rm -f "$HOME/.config/autostart/omarchy-enable-extension.desktop"'
Hidden=false
NoDisplay=true
X-GNOME-Autostart-enabled=true
AUTOEOF
    echo "    [ok] Extension queued to auto-enable automatically on next login/reboot!"
fi

echo ""
echo "Done! Installed:"
echo "  • 16 built-in Omarchy themes   -> $CONFIG_DIR/themes/"
echo "  • 16 static 1080p wallpapers   -> $CONFIG_DIR/backgrounds/<theme>/"
echo "  • 10 live looping MP4 videos   -> $CONFIG_DIR/backgrounds/<theme>/*-live.mp4"
echo "  • GNOME Shell extension        -> $EXT_DIR"
echo "  • Settings app launcher        -> Omarchy Themes (or run: omarchy-settings)"
echo "  • CLI commands                 -> omarchy-theme, omarchy-bg, omarchy-settings"
echo ""
echo "Quick tip: Drop any .mp4/.webm/.mkv/.mov/.gif video into:"
echo "  ~/.config/omarchy/backgrounds/<theme>/"
echo "and pick it from the Omarchy top-bar menu or run: omarchy-bg add <video.mp4>"
