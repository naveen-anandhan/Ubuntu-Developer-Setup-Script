#!/bin/bash
set -euo pipefail

# ------------------------------------------------------------------
# Ubuntu Machine Setup Script
# Installs & configures the latest versions of:
#   - MySQL Server (root password auth for localhost & 127.0.0.1)
#   - MySQL Workbench (snap)
#   - VS Code
#   - Microsoft Edge
#   - Google Chrome
#   - GitHub Desktop (latest release from GitHub)
#   - Docker Engine (with Compose & Buildx) + Docker Desktop
#   - Python 3 (pip, venv)
#   - Postman (snap)
#   - Git & CLI essentials (curl, wget, gnupg, ca-certificates)
#   - Omarchy Themes & Live Video Wallpaper (16 themes, 10 live MP4s, GNOME extension)
#   - Optional: Caps Lock -> Ctrl remap (GNOME)
#
# Usage:
#   chmod +x setup.sh
#   ./setup.sh
# ------------------------------------------------------------------

export DEBIAN_FRONTEND=noninteractive

ARCH=$(dpkg --print-architecture)
UBUNTU_CODENAME=$(. /etc/os-release && echo "${UBUNTU_CODENAME:-$VERSION_CODENAME}")
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
TMP_DIR=$(mktemp -d)
trap 'rm -rf "$TMP_DIR"' EXIT

is_installed() {
    dpkg-query -W -f='${Status}' "$1" 2>/dev/null | grep -q "install ok installed"
}

echo "🚀 Starting machine setup ($ARCH, $UBUNTU_CODENAME)..."

# Cache sudo credentials upfront so later checks don't stall on prompts
sudo -v

# ------------------------------------------------------------------
# Prompt for MySQL root password upfront (if not already configured)
# ------------------------------------------------------------------
MYSQL_PASS=""
ROOT_PLUGIN=""

if is_installed mysql-server && systemctl is-active --quiet mysql; then
    ROOT_PLUGIN=$(sudo mysql -Nse "SELECT plugin FROM mysql.user WHERE user='root' AND host='localhost';" 2>/dev/null || echo "password")
fi

if [ "$ROOT_PLUGIN" = "caching_sha2_password" ] || [ "$ROOT_PLUGIN" = "password" ]; then
    echo "✅ MySQL root password login already configured. Skipping prompt."
else
    while true; do
        read -r -s -p "Enter MySQL password for root: " MYSQL_PASS
        echo ""
        if [ -z "$MYSQL_PASS" ]; then
            echo "⚠️  Password cannot be empty. Please try again."
            continue
        fi
        read -r -s -p "Confirm MySQL password for root: " MYSQL_PASS_CONFIRM
        echo ""
        if [ "$MYSQL_PASS" != "$MYSQL_PASS_CONFIRM" ]; then
            echo "⚠️  Passwords do not match. Please try again."
            continue
        fi
        unset MYSQL_PASS_CONFIRM
        break
    done
fi

# ------------------------------------------------------------------
# Step 1: System update & core prerequisites
# ------------------------------------------------------------------
echo "🔄 Updating system and installing prerequisites..."
sudo dpkg --configure -a || true
sudo apt update -y
sudo apt upgrade -y
sudo systemctl daemon-reload

sudo apt install -y \
    ca-certificates \
    curl \
    wget \
    gnupg \
    git \
    python3 \
    python3-pip \
    python3-venv \
    mysql-server

sudo install -m 0755 -d /etc/apt/keyrings

# ------------------------------------------------------------------
# Step 2: Configure MySQL Server (root user with password auth)
# ------------------------------------------------------------------
echo "🐬 Configuring MySQL Server..."
sudo systemctl enable --now mysql

if [ -n "$MYSQL_PASS" ]; then
    ROOT_PLUGIN=$(sudo mysql -Nse "SELECT plugin FROM mysql.user WHERE user='root' AND host='localhost';" 2>/dev/null || echo "")
    if [ "$ROOT_PLUGIN" = "auth_socket" ]; then
        echo "👤 Configuring MySQL 'root' user for password login..."
        ESCAPED_PASS=${MYSQL_PASS//\\/\\\\}
        ESCAPED_PASS=${ESCAPED_PASS//\'/\'\'}
        sudo mysql <<EOF
CREATE USER IF NOT EXISTS 'root'@'127.0.0.1' IDENTIFIED WITH caching_sha2_password BY '$ESCAPED_PASS';
ALTER USER 'root'@'127.0.0.1' IDENTIFIED WITH caching_sha2_password BY '$ESCAPED_PASS';
GRANT ALL PRIVILEGES ON *.* TO 'root'@'127.0.0.1' WITH GRANT OPTION;
ALTER USER 'root'@'localhost' IDENTIFIED WITH caching_sha2_password BY '$ESCAPED_PASS';
FLUSH PRIVILEGES;
EOF
        unset ESCAPED_PASS
    elif [ -n "$ROOT_PLUGIN" ]; then
        echo "✅ MySQL 'root' already uses '$ROOT_PLUGIN'."
    fi
    unset MYSQL_PASS
fi

# ------------------------------------------------------------------
# Step 3: Add APT repositories & GPG keys (single apt update after)
# ------------------------------------------------------------------
echo "🔑 Adding official APT repositories..."

# Microsoft key (shared by VS Code and Microsoft Edge)
curl -fsSL https://packages.microsoft.com/keys/microsoft.asc | \
    sudo gpg --dearmor --yes -o /etc/apt/keyrings/microsoft.gpg
sudo chmod a+r /etc/apt/keyrings/microsoft.gpg

# VS Code
sudo rm -f /etc/apt/sources.list.d/vscode.*
echo "deb [arch=amd64,arm64,armhf signed-by=/etc/apt/keyrings/microsoft.gpg] https://packages.microsoft.com/repos/code stable main" | \
    sudo tee /etc/apt/sources.list.d/vscode.list > /dev/null

# Microsoft Edge (amd64 only)
if [ "$ARCH" = "amd64" ]; then
    sudo rm -f /etc/apt/sources.list.d/microsoft-edge.*
    echo "deb [arch=amd64 signed-by=/etc/apt/keyrings/microsoft.gpg] https://packages.microsoft.com/repos/edge stable main" | \
        sudo tee /etc/apt/sources.list.d/microsoft-edge.list > /dev/null
fi

# Docker Engine
curl -fsSL https://download.docker.com/linux/ubuntu/gpg | \
    sudo gpg --dearmor --yes -o /etc/apt/keyrings/docker.gpg
sudo chmod a+r /etc/apt/keyrings/docker.gpg
sudo rm -f /etc/apt/sources.list.d/docker.*
echo "deb [arch=$ARCH signed-by=/etc/apt/keyrings/docker.gpg] https://download.docker.com/linux/ubuntu $UBUNTU_CODENAME stable" | \
    sudo tee /etc/apt/sources.list.d/docker.list > /dev/null

# Google Chrome (amd64 only)
if [ "$ARCH" = "amd64" ]; then
    curl -fsSL https://dl.google.com/linux/linux_signing_key.pub | \
        sudo gpg --dearmor --yes -o /etc/apt/keyrings/google-chrome.gpg
    sudo chmod a+r /etc/apt/keyrings/google-chrome.gpg
    sudo rm -f /etc/apt/sources.list.d/google-chrome.*
    echo "deb [arch=amd64 signed-by=/etc/apt/keyrings/google-chrome.gpg] https://dl.google.com/linux/chrome/deb/ stable main" | \
        sudo tee /etc/apt/sources.list.d/google-chrome.list > /dev/null
fi

# ------------------------------------------------------------------
# Step 4: Install all APT packages (latest available)
# ------------------------------------------------------------------
echo "📦 Installing VS Code, Docker Engine, Edge, and Chrome..."
APT_PACKAGES=(
    code
    docker-ce
    docker-ce-cli
    containerd.io
    docker-buildx-plugin
    docker-compose-plugin
)
if [ "$ARCH" = "amd64" ]; then
    APT_PACKAGES+=(microsoft-edge-stable google-chrome-stable)
fi

sudo apt update -y
sudo apt install -y "${APT_PACKAGES[@]}"
sudo usermod -aG docker "$USER"

# ------------------------------------------------------------------
# Step 5: GitHub Desktop (latest release .deb)
# ------------------------------------------------------------------
echo "🐙 Checking GitHub Desktop..."
if [ "$ARCH" = "amd64" ]; then
    if is_installed github-desktop; then
        echo "✅ GitHub Desktop already installed."
    else
        LATEST_URL=$(curl -fsSL https://api.github.com/repos/shiftkey/desktop/releases/latest | python3 -c "
import json, sys
data = json.load(sys.stdin)
for asset in data.get('assets', []):
    name = asset.get('name', '').lower()
    if name.endswith('.deb') and 'amd64' in name:
        print(asset['browser_download_url'])
        break
" || true)

        if [ -n "$LATEST_URL" ]; then
            echo "⬇️  Downloading GitHub Desktop..."
            curl -fL --progress-bar -o "$TMP_DIR/github-desktop.deb" "$LATEST_URL"
            sudo apt install -y "$TMP_DIR/github-desktop.deb"
        else
            echo "⚠️  Could not fetch latest GitHub Desktop URL. Skipping."
        fi
    fi
else
    echo "ℹ️  Skipping GitHub Desktop (no amd64 build on $ARCH)."
fi

# ------------------------------------------------------------------
# Step 6: Docker Desktop (latest .deb)
# ------------------------------------------------------------------
echo "🐳 Checking Docker Desktop..."
if [ "$ARCH" = "amd64" ]; then
    if is_installed docker-desktop; then
        echo "✅ Docker Desktop already installed."
    else
        echo "⬇️  Downloading Docker Desktop..."
        curl -fL --progress-bar -o "$TMP_DIR/docker-desktop.deb" \
            "https://desktop.docker.com/linux/main/amd64/docker-desktop-amd64.deb"
        sudo apt install -y "$TMP_DIR/docker-desktop.deb"
    fi
else
    echo "ℹ️  Skipping Docker Desktop (amd64 only)."
fi

# ------------------------------------------------------------------
# Step 7: Snap apps (MySQL Workbench & Postman)
# ------------------------------------------------------------------
echo "📦 Installing/refreshing Snap apps..."
if command -v snap >/dev/null 2>&1; then
    sudo snap install mysql-workbench-community || sudo snap refresh mysql-workbench-community || true
    sudo snap connect mysql-workbench-community:password-manager-service || true
    sudo snap install postman || sudo snap refresh postman || true
else
    echo "⚠️  snap is not available; skipping MySQL Workbench and Postman."
fi

# ------------------------------------------------------------------
# Step 8: Omarchy Themes & Live Video Wallpaper (GNOME / Wayland)
# ------------------------------------------------------------------
echo "🎬 Installing Omarchy Themes & Live Video Wallpaper..."
sudo apt install -y \
    python3-gi \
    python3-cairo \
    gir1.2-glib-2.0 \
    gir1.2-gtk-4.0 \
    gir1.2-adw-1 \
    gir1.2-gstreamer-1.0 \
    gstreamer1.0-tools \
    gstreamer1.0-plugins-base \
    gstreamer1.0-plugins-good \
    gstreamer1.0-plugins-ugly \
    gstreamer1.0-libav \
    gstreamer1.0-gl \
    libglib2.0-bin \
    desktop-file-utils \
    zenity

# Optional video thumbnailer (available on newer Ubuntu releases; Python fallback exists)
sudo apt install -y gst-video-thumbnailer || true

OMARCHY_SRC="$SCRIPT_DIR/omarchy-ubuntu"
if [ ! -f "$OMARCHY_SRC/install.sh" ]; then
    echo "⬇️  Fetching Omarchy wallpaper files from GitHub..."
    git clone --depth 1 https://github.com/naveen-anandhan/Ubuntu-Developer-Setup-Script.git "$TMP_DIR/repo"
    OMARCHY_SRC="$TMP_DIR/repo/omarchy-ubuntu"
fi

if [ -f "$OMARCHY_SRC/install.sh" ]; then
    chmod +x "$OMARCHY_SRC/install.sh"
    "$OMARCHY_SRC/install.sh"
else
    echo "⚠️  Could not locate omarchy-ubuntu/install.sh; skipping video wallpaper setup."
fi

# ------------------------------------------------------------------
# Step 9: Cleanup & Desktop Customization
# ------------------------------------------------------------------
sudo apt autoremove -y

if command -v gsettings >/dev/null 2>&1 && [ -n "${DBUS_SESSION_BUS_ADDRESS:-}" ]; then
    echo "⌨️  Mapping Caps Lock to Control..."
    gsettings set org.gnome.desktop.input-sources xkb-options "['ctrl:nocaps']" || true
fi

# ------------------------------------------------------------------
# Summary
# ------------------------------------------------------------------
echo "------------------------------------------------"
echo "✅ Setup complete!"
echo "🐬 MySQL Server (user: root, localhost & 127.0.0.1)"
echo "🛠  MySQL Workbench"
echo "📝 VS Code"
echo "🐍 Python 3 (pip, venv) & Git"
echo "🌐 Microsoft Edge"
echo "🌐 Google Chrome"
echo "🐙 GitHub Desktop"
echo "📮 Postman"
echo "🐳 Docker Engine & Docker Desktop"
echo "🎬 Omarchy Themes & Live Wallpaper (run: omarchy-settings)"
echo "⌨️  Caps Lock mapped to Control (GNOME)"
echo "------------------------------------------------"
echo "ℹ️  After reboot/login, enable the wallpaper extension if not active yet:"
echo "    gnome-extensions enable omarchy-wallpaper@local"
echo "ℹ️  Add any video wallpaper anytime:"
echo "    omarchy-bg add ~/Downloads/your-video.mp4"
echo "------------------------------------------------"

read -r -p "🔁 Reboot now to finalize Docker setup? [y/N]: " REBOOT_CHOICE
if [[ "${REBOOT_CHOICE,,}" == "y" || "${REBOOT_CHOICE,,}" == "yes" ]]; then
    sudo reboot
else
    echo "ℹ️  Remember to reboot later so Docker group changes take effect."
fi
