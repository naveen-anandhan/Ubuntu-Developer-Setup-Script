# Ubuntu-Developer-Setup-Script

Ubuntu Developer Setup Script

## Installs
- MySQL Server + Workbench
- VS Code
- Python 3 (`pip`, `venv`) & Git
- Microsoft Edge & Google Chrome
- Postman
- GitHub Desktop
- Docker Engine & Docker Desktop
- **Omarchy Themes & Live Video Wallpaper** (`omarchy-ubuntu/`)
  - 16 built-in themes + 16 static 1080p wallpapers + 10 seamless looping live `.mp4` wallpapers (generated automatically on install)
  - Native Wayland GNOME Shell live video wallpaper extension (`omarchy-wallpaper@local`)
  - GTK4 + Libadwaita **Omarchy Themes** settings app with drag-and-drop video import
  - CLI commands: `omarchy-settings`, `omarchy-theme`, `omarchy-bg`
- Caps Lock remapped to Control (GNOME)

## Usage

```bash
git clone https://github.com/naveen-anandhan/Ubuntu-Developer-Setup-Script.git
cd Ubuntu-Developer-Setup-Script
chmod +x setup.sh
./setup.sh
```

You will be asked to create a MySQL root password if not already configured, and prompted to reboot at the end.

## Omarchy Live Video Wallpaper

After rebooting/logging in once, make sure the extension is enabled:

```bash
gnome-extensions enable omarchy-wallpaper@local
```

Then:
- **Open settings GUI:** `omarchy-settings` (or launch **Omarchy Themes** from the app menu)
- **Add any video (`.mp4`, `.webm`, `.mkv`, `.mov`, `.gif`):**
  ```bash
  omarchy-bg add ~/Downloads/your-video.mp4
  ```
- **Or drop videos directly into:** `~/.config/omarchy/backgrounds/<theme>/`
- **Quick controls:**
  - `omarchy-theme menu` — popup theme picker (optional hotkey: `Super + Ctrl + T`)
  - `omarchy-bg next` — cycle wallpapers/videos (optional hotkey: `Super + Ctrl + W`)
  - `omarchy-bg toggle` — pause / resume live video
  - `omarchy-bg open` — open active theme's backgrounds folder
