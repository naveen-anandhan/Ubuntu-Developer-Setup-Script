#!/bin/bash
set -e

# ------------------------------------------
# Setup Script: VS Code, MySQL, Python, Edge, git-desktop, docker, postman.
# ------------------------------------------

#I have update step 3 if not worked try download mysql workbench manually and uncomment step 3 manual then run again.
# step 1: First download MySQL Workbench installer
#   Path : https://dev.mysql.com/downloads/workbench/
#   EG:   mysql-workbench-community_8.0.43-1ubuntu22.04_amd64.deb

#step 2: chmod +x setup.sh
#step 3: ./setup.sh
#step 4: create password for MySQL
# Script only ask for create new Password for MySQL workbench other then that every thing automatic
# After that it will reboot you have every thing

echo "🚀 Starting machine setup..."
export DEBIAN_FRONTEND=noninteractive


MYSQL_PASS=""

ROOT_PLUGIN=""
if command -v mysql >/dev/null 2>&1 && systemctl is-active --quiet mysql; then
    ROOT_PLUGIN=$(sudo mysql -Nse "SELECT plugin FROM mysql.user WHERE user='root' AND host='localhost';" 2>/dev/null || echo "password")
fi

if [ "$ROOT_PLUGIN" = "caching_sha2_password" ] || [ "$ROOT_PLUGIN" = "password" ]; then
    echo "✅ MySQL root password login already configured. Password not needed."
else
    read -sp "Enter MySQL password for root: " MYSQL_PASS
    echo ""
fi

# ------------------------------------------------
# Step 1: System Fix & Update
# ------------------------------------------------
sudo dpkg --configure -a || true
sudo apt update -y
sudo apt upgrade -y
sudo systemctl daemon-reload

# ------------------------------------------------
# Step 2: MySQL Server & User
# ------------------------------------------------
sudo apt install -y mysql-server
sudo systemctl start mysql || true

if [ -n "$MYSQL_PASS" ]; then
    ROOT_PLUGIN=$(sudo mysql -Nse "SELECT plugin FROM mysql.user WHERE user='root' AND host='localhost';" 2>/dev/null || echo "")
    if [ "$ROOT_PLUGIN" = "auth_socket" ]; then
        echo "👤 Configuring MySQL 'root' user with password..."
        ESCAPED_PASS=${MYSQL_PASS//\\/\\\\}
        ESCAPED_PASS=${ESCAPED_PASS//\'/\'\'}
        sudo mysql -e "CREATE USER IF NOT EXISTS 'root'@'127.0.0.1' IDENTIFIED WITH caching_sha2_password BY '$ESCAPED_PASS'; ALTER USER 'root'@'127.0.0.1' IDENTIFIED WITH caching_sha2_password BY '$ESCAPED_PASS'; GRANT ALL PRIVILEGES ON *.* TO 'root'@'127.0.0.1' WITH GRANT OPTION; ALTER USER 'root'@'localhost' IDENTIFIED WITH caching_sha2_password BY '$ESCAPED_PASS'; FLUSH PRIVILEGES;"
    elif [ -n "$ROOT_PLUGIN" ]; then
        echo "✅ MySQL 'root' already uses '$ROOT_PLUGIN'."
    fi
else
    echo "✅ Skipping MySQL 'root' password change."
fi
#-----------Manual step 3 for downloaded mysql-workbench------------

#-- after download the mysql-workbench uncomment below and run it again

#cd ~/Downloads/

#if ls mysql-workbench-community*.deb 1> /dev/null 2>&1; then
#    sudo apt install ./mysql-workbench-community*.deb -y
#else
#    echo "MySQL Workbench .deb file not found in ~/Downloads. Skipping..."
#fi

# ------------------------------------------------
# Step 3: MySQL Workbench
# ------------------------------------------------
echo "Installing MySQL Workbench..."
sudo snap install mysql-workbench-community || true

# ------------------------------------------------
# Step 4: VS Code
# ------------------------------------------------
echo "Installing VS Code..."
sudo rm -f /etc/apt/sources.list.d/vscode.*

if [ ! -f /usr/share/keyrings/packages.microsoft.gpg ]; then
    wget -qO- https://packages.microsoft.com/keys/microsoft.asc | \
    sudo gpg --dearmor -o /usr/share/keyrings/packages.microsoft.gpg
fi

echo "deb [arch=amd64 signed-by=/usr/share/keyrings/packages.microsoft.gpg] https://packages.microsoft.com/repos/code stable main" | \
sudo tee /etc/apt/sources.list.d/vscode.list > /dev/null

sudo apt update
sudo apt install -y code

# ------------------------------------------------
# Step 5: Microsoft Edge
# ------------------------------------------------
echo "Installing Microsoft Edge..."
sudo rm -f /etc/apt/sources.list.d/microsoft-edge.list

if [ ! -f /usr/share/keyrings/microsoft-edge.gpg ]; then
    wget -qO- https://packages.microsoft.com/keys/microsoft.asc | \
    sudo gpg --dearmor -o /usr/share/keyrings/microsoft-edge.gpg
fi

echo "deb [arch=amd64 signed-by=/usr/share/keyrings/microsoft-edge.gpg] https://packages.microsoft.com/repos/edge stable main" | \
sudo tee /etc/apt/sources.list.d/microsoft-edge.list > /dev/null

sudo apt update
sudo apt install -y microsoft-edge-stable

# ------------------------------------------------
# Step 6: GitHub Desktop
# ------------------------------------------------
echo "Installing GitHub Desktop..."
if ! dpkg -l | grep -q github-desktop; then
    LATEST_URL=$(curl -s https://api.github.com/repos/shiftkey/desktop/releases/latest | \
        grep browser_download_url | grep linux-amd64 | grep .deb | head -n 1 | cut -d '"' -f 4)

    if [ -n "$LATEST_URL" ]; then
        wget -q -O /tmp/github-desktop.deb "$LATEST_URL"
        sudo apt install -y /tmp/github-desktop.deb
        rm /tmp/github-desktop.deb
    else
        echo "⚠️ Could not fetch GitHub Desktop."
    fi
else
    echo "✅ GitHub Desktop already installed."
fi

# ------------------------------------------------
# Step 7: Docker Engine + Desktop
# ------------------------------------------------
echo "Installing Docker..."
sudo rm -f /etc/apt/sources.list.d/docker.list

sudo apt install -y ca-certificates curl gnupg
sudo install -m 0755 -d /etc/apt/keyrings

[ ! -f /etc/apt/keyrings/docker.gpg ] && \
curl -fsSL https://download.docker.com/linux/ubuntu/gpg | \
sudo gpg --dearmor -o /etc/apt/keyrings/docker.gpg

echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.gpg] https://download.docker.com/linux/ubuntu $(. /etc/os-release && echo "$VERSION_CODENAME") stable" | \
sudo tee /etc/apt/sources.list.d/docker.list > /dev/null

sudo apt update
sudo apt install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin

echo "Installing Docker Desktop..."
wget -q -O /tmp/docker-desktop.deb https://desktop.docker.com/linux/main/amd64/docker-desktop-amd64.deb
sudo apt install -y /tmp/docker-desktop.deb
rm /tmp/docker-desktop.deb

sudo usermod -aG docker $USER

# ------------------------------------------------
# Step 8: Python Essentials
# ------------------------------------------------
sudo apt install -y python3 python3-pip python3-venv

# ------------------------------------------------
# Final Polish
# ------------------------------------------------
sudo snap install postman || true
sudo apt autoremove -y

# ------------------------------------------------
# Step 9: Chrome
# ------------------------------------------------
sudo apt install -y wget gnupg ca-certificates

KEYRING="/usr/share/keyrings/google-chrome.gpg"
LISTFILE="/etc/apt/sources.list.d/google-chrome.list"

if [ ! -f "$KEYRING" ]; then
  echo "Adding Google signing key..."
  wget -q -O - https://dl.google.com/linux/linux_signing_key.pub | \
  sudo gpg --dearmor -o "$KEYRING"
fi

if [ ! -f "$LISTFILE" ]; then
  echo "Adding Chrome repository..."
  echo "deb [arch=amd64 signed-by=$KEYRING] http://dl.google.com/linux/chrome/deb/ stable main" | \
  sudo tee "$LISTFILE" > /dev/null
fi

sudo apt update
sudo apt install -y google-chrome-stable

# --- Desktop & Input Customization ---
# Map Caps Lock to Control for a better development workflow
echo "Setting Caps Lock to Control..."
gsettings set org.gnome.desktop.input-sources xkb-options "['ctrl:nocaps']"

# -------------------------------
# Confirmation Messages
# -------------------------------
echo "------------------------------------------------"
echo "✅ Installation complete!"
echo "🛠 MySQL Server and Workbench installed."
echo "📝 VS Code installed."
echo "🐍 Python installed."
echo "🌐 Microsoft Edge installed."
echo "🌐 Chrome installed."
echo "🛠 GitHub desktop installed"
echo "🛠 Postman installed"
echo "🐳 Docker installed"
echo "---------------------------------------"
echo "------------------------------------------------"

echo ""
echo "🔁 System will reboot in 10 seconds to finalize Docker setup..."
sleep 10
sudo reboot
