"""Shared core engine for Omarchy Themes & Live Wallpaper on Ubuntu GNOME."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import time
from pathlib import Path
from typing import Any

from themes_data import BUILTIN_THEMES

CONFIG_DIR = Path.home() / ".config" / "omarchy"
THEMES_DIR = CONFIG_DIR / "themes"
BACKGROUNDS_DIR = CONFIG_DIR / "backgrounds"
CURRENT_DIR = CONFIG_DIR / "current"
CURRENT_THEME_DIR = CURRENT_DIR / "theme"
CURRENT_THEME_FILE = CURRENT_DIR / "theme-name"
CURRENT_BG_FILE = CURRENT_DIR / "background"
STATE_FILE = CURRENT_DIR / "state.json"
CACHE_DIR = Path.home() / ".cache" / "omarchy"
POSTERS_DIR = CACHE_DIR / "posters"
PTYXIS_PALETTES_DIR = Path.home() / ".local" / "share" / "org.gnome.Ptyxis" / "palettes"

EXTENSION_UUID = "omarchy-wallpaper@local"
EXTENSION_SCHEMA = "org.gnome.shell.extensions.omarchy-wallpaper"

VIDEO_EXTENSIONS = {".mp4", ".webm", ".mkv", ".mov", ".avi", ".m4v", ".gif"}
IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp", ".bmp"}
ALL_MEDIA_EXTENSIONS = VIDEO_EXTENSIONS | IMAGE_EXTENSIONS

DEFAULT_STATE: dict[str, Any] = {
    "theme": "tokyo-night",
    "background": "",
    "poster": "",
    "is_video": False,
    "video_enabled": True,
    "muted": True,
    "volume": 0.0,
    "scaling": "cover",
    "pause_on_fullscreen": True,
    "play_intros": True,
    "intro_path": "",
    "apply_dock_theme": True,
    "apply_terminal_palette": True,
    "apply_gtk_accent": False,
    "paused": False,
    "timestamp": 0,
}


def ensure_dirs() -> None:
    for d in (
        CONFIG_DIR,
        THEMES_DIR,
        BACKGROUNDS_DIR,
        CURRENT_DIR,
        CURRENT_THEME_DIR,
        POSTERS_DIR,
        PTYXIS_PALETTES_DIR,
    ):
        d.mkdir(parents=True, exist_ok=True)


def is_video_file(path: str | Path) -> bool:
    return Path(path).suffix.lower() in VIDEO_EXTENSIONS


def is_image_file(path: str | Path) -> bool:
    return Path(path).suffix.lower() in IMAGE_EXTENSIONS


def load_state() -> dict[str, Any]:
    ensure_dirs()
    state = dict(DEFAULT_STATE)
    if STATE_FILE.exists():
        try:
            loaded = json.loads(STATE_FILE.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                state.update(loaded)
        except (OSError, json.JSONDecodeError):
            pass
    return state


def save_state(state: dict[str, Any]) -> dict[str, Any]:
    ensure_dirs()
    state = dict(state)
    state["timestamp"] = time.time()
    tmp = STATE_FILE.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(state, indent=2), encoding="utf-8")
    tmp.replace(STATE_FILE)

    CURRENT_THEME_FILE.write_text(str(state.get("theme", "tokyo-night")) + "\n", encoding="utf-8")
    bg = state.get("background", "")
    if bg:
        CURRENT_BG_FILE.write_text(str(bg) + "\n", encoding="utf-8")
    _sync_gsettings_extension(state)
    return state


def _sync_gsettings_extension(state: dict[str, Any]) -> None:
    ext_schema_dir = Path.home() / ".local" / "share" / "gnome-shell" / "extensions" / EXTENSION_UUID / "schemas"
    if not (ext_schema_dir / "gschemas.compiled").exists():
        return
    base = ["gsettings", "--schemadir", str(ext_schema_dir), "set", EXTENSION_SCHEMA]
    mapping = [
        ("active-theme", f"{state.get('theme', 'tokyo-night')}"),
        ("active-background", f"{state.get('background', '')}"),
        ("video-enabled", "true" if state.get("video_enabled", True) else "false"),
        ("muted", "true" if state.get("muted", True) else "false"),
        ("volume", f"{float(state.get('volume', 0.0)):.2f}"),
        ("pause-on-fullscreen", "true" if state.get("pause_on_fullscreen", True) else "false"),
        ("play-intros", "true" if state.get("play_intros", True) else "false"),
        ("video-scaling", f"{state.get('scaling', 'cover')}"),
        ("paused", "true" if state.get("paused", False) else "false"),
    ]
    for key, val in mapping:
        try:
            subprocess.run(base + [key, val], check=False, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except OSError:
            pass


def install_builtin_theme_files() -> None:
    """Write built-in theme.json manifests and background folders if absent."""
    ensure_dirs()
    for theme in BUILTIN_THEMES:
        tdir = THEMES_DIR / theme["id"]
        tdir.mkdir(parents=True, exist_ok=True)
        manifest = tdir / "theme.json"
        if not manifest.exists():
            manifest.write_text(json.dumps(theme, indent=2), encoding="utf-8")
        bg_dir = BACKGROUNDS_DIR / theme["id"]
        bg_dir.mkdir(parents=True, exist_ok=True)
        (bg_dir / "intros").mkdir(exist_ok=True)
        (bg_dir / "loops").mkdir(exist_ok=True)


def load_themes() -> list[dict[str, Any]]:
    """Return built-in + custom user themes from ~/.config/omarchy/themes."""
    install_builtin_theme_files()
    by_id: dict[str, dict[str, Any]] = {}
    for theme in BUILTIN_THEMES:
        by_id[theme["id"]] = dict(theme)

    if THEMES_DIR.exists():
        for entry in sorted(THEMES_DIR.iterdir()):
            if not entry.is_dir():
                continue
            manifest = entry / "theme.json"
            if manifest.exists():
                try:
                    data = json.loads(manifest.read_text(encoding="utf-8"))
                    if isinstance(data, dict):
                        tid = data.get("id") or entry.name
                        data.setdefault("id", tid)
                        data.setdefault("name", tid.replace("-", " ").title())
                        data.setdefault("scheme", "dark")
                        data.setdefault("accent_gnome", "blue")
                        data.setdefault("bg", "#1a1b26")
                        data.setdefault("surface", "#24283b")
                        data.setdefault("fg", "#c0caf5")
                        data.setdefault("muted", "#565f89")
                        data.setdefault("accent", "#7aa2f7")
                        data.setdefault("accent2", data["accent"])
                        data.setdefault("accent3", data["accent"])
                        data.setdefault("warm", "#ff9e64")
                        data.setdefault("dock_color", data["bg"])
                        data.setdefault("dock_opacity", 0.80)
                        data.setdefault("terminal", [])
                        by_id[tid] = data
                except (OSError, json.JSONDecodeError):
                    continue
            elif entry.name not in by_id:
                by_id[entry.name] = {
                    "id": entry.name,
                    "name": entry.name.replace("-", " ").title(),
                    "description": "Custom Omarchy theme",
                    "scheme": "dark",
                    "accent_gnome": "blue",
                    "bg": "#1e1e2e",
                    "surface": "#313244",
                    "fg": "#cdd6f4",
                    "muted": "#6c7086",
                    "accent": "#89b4fa",
                    "accent2": "#74c7ec",
                    "accent3": "#cba6f7",
                    "warm": "#fab387",
                    "dock_color": "#181825",
                    "dock_opacity": 0.80,
                    "terminal": [],
                }
    order = {t["id"]: i for i, t in enumerate(BUILTIN_THEMES)}
    return sorted(by_id.values(), key=lambda t: (order.get(t["id"], 999), t["name"].lower()))


def get_theme(theme_id: str) -> dict[str, Any]:
    themes = load_themes()
    for t in themes:
        if t["id"] == theme_id or t["name"].lower() == theme_id.lower():
            return t
    return themes[0]


def get_theme_bg_dir(theme_id: str) -> Path:
    d = BACKGROUNDS_DIR / theme_id
    d.mkdir(parents=True, exist_ok=True)
    return d


def find_matching_intro(bg_path: Path) -> str:
    """Return matching intro clip path inside intros/<stem>.{mp4,webm,...} if present."""
    if not bg_path.exists():
        return ""
    intros_dir = bg_path.parent / "intros"
    if not intros_dir.is_dir():
        return ""
    stem = bg_path.stem
    for ext in VIDEO_EXTENSIONS:
        candidate = intros_dir / f"{stem}{ext}"
        if candidate.is_file():
            return str(candidate)
    return ""


def find_matching_still(video_path: Path) -> str:
    """If a video has a matching still image with the same stem (or without -live), return it."""
    stems = [video_path.stem]
    if video_path.stem.endswith("-live"):
        stems.append(video_path.stem[:-5])
    for stem in stems:
        for ext in IMAGE_EXTENSIONS:
            cand = video_path.with_name(f"{stem}{ext}")
            if cand.is_file():
                return str(cand)
    return ""


def list_backgrounds(theme_id: str | None = None, include_all: bool = False) -> list[dict[str, Any]]:
    ensure_dirs()
    items: list[dict[str, Any]] = []
    if include_all:
        dirs = [(p.name, p) for p in sorted(BACKGROUNDS_DIR.iterdir()) if p.is_dir()]
    else:
        tid = theme_id or load_state().get("theme", "tokyo-night")
        dirs = [(tid, get_theme_bg_dir(tid))]

    for tid, d in dirs:
        if not d.exists():
            continue
        files = sorted(
            [p for p in d.iterdir() if p.is_file() and p.suffix.lower() in ALL_MEDIA_EXTENSIONS],
            key=lambda p: (0 if is_video_file(p) else 1, p.name.lower()),
        )
        for p in files:
            vid = is_video_file(p)
            items.append(
                {
                    "path": str(p),
                    "name": p.name,
                    "stem": p.stem,
                    "theme": tid,
                    "is_video": vid,
                    "size_bytes": p.stat().st_size,
                    "intro_path": find_matching_intro(p) if not vid else "",
                    "is_builtin": p.name.startswith("omarchy-"),
                }
            )
    return items


def _poster_path_for(video_path: Path) -> Path:
    st = video_path.stat()
    key = f"{video_path.resolve()}:{st.st_size}:{int(st.st_mtime)}".encode("utf-8")
    digest = hashlib.sha1(key).hexdigest()[:16]
    return POSTERS_DIR / f"{digest}.png"


def generate_poster(video_path: str | Path, width: int = 1280) -> str:
    """Extract a crisp PNG poster frame from a video using installed GStreamer tools."""
    ensure_dirs()
    vpath = Path(video_path)
    if not vpath.is_file():
        return ""
    if is_image_file(vpath):
        return str(vpath)

    out = _poster_path_for(vpath)
    if out.exists() and out.stat().st_size > 0:
        return str(out)

    # First check if a matching still wallpaper exists in the same folder
    still = find_matching_still(vpath)
    if still and Path(still).stat().st_size > 0:
        return still

    # Use Ubuntu's installed gst-video-thumbnailer (super fast & safe)
    if shutil.which("gst-video-thumbnailer"):
        try:
            subprocess.run(
                ["gst-video-thumbnailer", "-s", str(width), "-p", str(vpath), "-o", str(out)],
                check=False,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=12,
            )
            if out.exists() and out.stat().st_size > 0:
                return str(out)
        except (OSError, subprocess.SubprocessError):
            pass

    # Fallback: GStreamer uridecodebin + gdkpixbufsink via python3 gi
    try:
        import gi

        gi.require_version("Gst", "1.0")
        gi.require_version("GdkPixbuf", "2.0")
        from gi.repository import GdkPixbuf, Gst  # noqa: F401

        Gst.init(None)
        uri = vpath.resolve().as_uri()
        pipe_str = (
            f'uridecodebin uri="{uri}" ! videoconvert ! videoscale ! '
            f'video/x-raw,width={width},pixel-aspect-ratio=1/1 ! '
            f'gdkpixbufsink name=sink post-messages=true'
        )
        pipeline = Gst.parse_launch(pipe_str)
        sink = pipeline.get_by_name("sink")
        pipeline.set_state(Gst.State.PAUSED)
        pipeline.get_state(5 * Gst.SECOND)
        # Seek to ~1s so fade-in frames aren't black
        pipeline.seek_simple(Gst.Format.TIME, Gst.SeekFlags.FLUSH | Gst.SeekFlags.KEY_UNIT, 1 * Gst.SECOND)
        pipeline.get_state(5 * Gst.SECOND)
        pixbuf = sink.get_property("last-pixbuf")
        pipeline.set_state(Gst.State.NULL)
        if pixbuf is not None:
            pixbuf.savev(str(out), "png", [], [])
            if out.exists() and out.stat().st_size > 0:
                return str(out)
    except Exception:
        pass

    return ""


def _gsettings_set(schema: str, key: str, value: str) -> bool:
    try:
        r = subprocess.run(
            ["gsettings", "set", schema, key, value],
            check=False,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        return r.returncode == 0
    except OSError:
        return False


def _set_gnome_static_wallpaper(image_path: str | Path) -> None:
    p = Path(image_path)
    if not p.is_file():
        return
    uri = p.resolve().as_uri()
    _gsettings_set("org.gnome.desktop.background", "picture-uri", uri)
    _gsettings_set("org.gnome.desktop.background", "picture-uri-dark", uri)
    _gsettings_set("org.gnome.desktop.background", "picture-options", "zoom")
    _gsettings_set("org.gnome.desktop.screensaver", "picture-uri", uri)
    _gsettings_set("org.gnome.desktop.screensaver", "picture-options", "zoom")


def _write_theme_palette_files(theme: dict[str, Any]) -> None:
    ensure_dirs()
    # JSON palette
    (CURRENT_THEME_DIR / "colors.json").write_text(json.dumps(theme, indent=2), encoding="utf-8")

    # Shell exports
    lines = [
        f'OMARCHY_THEME="{theme["id"]}"',
        f'OMARCHY_THEME_NAME="{theme["name"]}"',
        f'OMARCHY_BG="{theme["bg"]}"',
        f'OMARCHY_SURFACE="{theme["surface"]}"',
        f'OMARCHY_FG="{theme["fg"]}"',
        f'OMARCHY_MUTED="{theme["muted"]}"',
        f'OMARCHY_ACCENT="{theme["accent"]}"',
        f'OMARCHY_ACCENT2="{theme["accent2"]}"',
        f'OMARCHY_ACCENT3="{theme["accent3"]}"',
    ]
    (CURRENT_THEME_DIR / "colors.sh").write_text("\n".join(lines) + "\n", encoding="utf-8")

    # CSS variables
    css = f"""/* Auto-generated by Omarchy Themes for Ubuntu */
@define-color omarchy_bg {theme["bg"]};
@define-color omarchy_surface {theme["surface"]};
@define-color omarchy_fg {theme["fg"]};
@define-color omarchy_muted {theme["muted"]};
@define-color omarchy_accent {theme["accent"]};
@define-color omarchy_accent2 {theme["accent2"]};
@define-color omarchy_accent3 {theme["accent3"]};
@define-color omarchy_warm {theme["warm"]};
"""
    (CURRENT_THEME_DIR / "colors.css").write_text(css, encoding="utf-8")

    # Ptyxis terminal palette (default Ubuntu 26.04 terminal)
    term = theme.get("terminal") or []
    if len(term) == 16:
        color_lines = "\n".join(f"Color{i}={term[i]}" for i in range(16))
        section = f"""Foreground={theme["fg"]}
Background={theme["bg"]}
Cursor={theme["accent"]}
{color_lines}"""
        palette = f"""[Palette]
Name=Omarchy ({theme["name"]})
Primary=true

[Dark]
{section}

[Light]
{section}
"""
        (CURRENT_THEME_DIR / "omarchy.palette").write_text(palette, encoding="utf-8")
        try:
            (PTYXIS_PALETTES_DIR / "omarchy.palette").write_text(palette, encoding="utf-8")
        except OSError:
            pass


def _apply_gtk_accent_css(theme: dict[str, Any], enable: bool) -> None:
    gtk4_css = Path.home() / ".config" / "gtk-4.0" / "gtk.css"
    start_mark = "/* omarchy-theme-start */"
    end_mark = "/* omarchy-theme-end */"
    existing = ""
    if gtk4_css.exists():
        existing = gtk4_css.read_text(encoding="utf-8")
    if start_mark in existing and end_mark in existing:
        s = existing.index(start_mark)
        e = existing.index(end_mark) + len(end_mark)
        existing = (existing[:s] + existing[e:]).strip() + ("\n" if existing.strip() else "")

    if enable:
        gtk4_css.parent.mkdir(parents=True, exist_ok=True)
        block = f"""{start_mark}
@define-color accent_color {theme["accent"]};
@define-color accent_bg_color {theme["accent"]};
@define-color accent_fg_color {theme["bg"] if theme.get("scheme") == "dark" else "#ffffff"};
{end_mark}
"""
        gtk4_css.write_text((existing.rstrip() + "\n\n" + block).lstrip(), encoding="utf-8")
    elif gtk4_css.exists():
        gtk4_css.write_text(existing, encoding="utf-8")


def _apply_desktop_theme(theme: dict[str, Any], state: dict[str, Any]) -> None:
    # Color scheme & accent color
    color_scheme = "default" if theme.get("scheme") == "light" else "prefer-dark"
    _gsettings_set("org.gnome.desktop.interface", "color-scheme", color_scheme)
    accent = theme.get("accent_gnome", "blue")
    _gsettings_set("org.gnome.desktop.interface", "accent-color", accent)

    # Ubuntu Dock (Dash to Dock) cohesive tint
    if state.get("apply_dock_theme", True):
        _gsettings_set("org.gnome.shell.extensions.dash-to-dock", "transparency-mode", "FIXED")
        _gsettings_set("org.gnome.shell.extensions.dash-to-dock", "custom-background-color", "true")
        _gsettings_set("org.gnome.shell.extensions.dash-to-dock", "background-color", theme["dock_color"])
        _gsettings_set(
            "org.gnome.shell.extensions.dash-to-dock",
            "background-opacity",
            f"{float(theme.get('dock_opacity', 0.80)):.2f}",
        )
        _gsettings_set(
            "org.gnome.shell.extensions.dash-to-dock",
            "custom-theme-customize-running-dots",
            "true",
        )
        _gsettings_set(
            "org.gnome.shell.extensions.dash-to-dock",
            "custom-theme-running-dots-color",
            theme["accent"],
        )

    # Optional subtle GTK4 accent override
    _apply_gtk_accent_css(theme, bool(state.get("apply_gtk_accent", False)))

    # Ptyxis terminal scheme hint
    if state.get("apply_terminal_palette", True):
        term_style = "light" if theme.get("scheme") == "light" else "dark"
        _gsettings_set("org.gnome.Ptyxis", "interface-style", term_style)


def apply_background(
    path: str | Path,
    theme_id: str | None = None,
    play_intro: bool = True,
    save: bool = True,
) -> dict[str, Any]:
    """Set either a still image or a video file as the desktop wallpaper."""
    state = load_state()
    p = Path(path).expanduser().resolve()
    if not p.is_file():
        raise FileNotFoundError(f"Background file not found: {p}")

    vid = is_video_file(p)
    poster = generate_poster(p) if vid else str(p)
    if poster:
        _set_gnome_static_wallpaper(poster)

    state["background"] = str(p)
    state["poster"] = poster
    state["is_video"] = vid
    state["intro_path"] = (
        find_matching_intro(p) if (not vid and play_intro and state.get("play_intros", True)) else ""
    )
    if theme_id:
        state["theme"] = theme_id
    state["paused"] = False

    if save:
        state = save_state(state)
    return state


def apply_theme(
    theme_id: str,
    background_path: str | Path | None = None,
    prefer_live: bool = True,
    update_desktop: bool = True,
) -> dict[str, Any]:
    """Switch the active Omarchy theme, palettes, GNOME colors, and background."""
    ensure_dirs()
    theme = get_theme(theme_id)
    state = load_state()
    state["theme"] = theme["id"]

    _write_theme_palette_files(theme)
    if update_desktop:
        _apply_desktop_theme(theme, state)

    chosen_bg: Path | None = None
    if background_path:
        cand = Path(background_path).expanduser().resolve()
        if cand.is_file():
            chosen_bg = cand

    if chosen_bg is None:
        bgs = list_backgrounds(theme["id"])
        if bgs:
            if prefer_live and state.get("video_enabled", True):
                vids = [b for b in bgs if b["is_video"]]
                pick = vids[0] if vids else bgs[0]
            else:
                stills = [b for b in bgs if not b["is_video"]]
                pick = stills[0] if stills else bgs[0]
            chosen_bg = Path(pick["path"])

    if chosen_bg is not None:
        vid = is_video_file(chosen_bg)
        poster = generate_poster(chosen_bg) if vid else str(chosen_bg)
        if poster:
            _set_gnome_static_wallpaper(poster)
        state["background"] = str(chosen_bg)
        state["poster"] = poster
        state["is_video"] = vid
        state["intro_path"] = (
            find_matching_intro(chosen_bg)
            if (not vid and state.get("play_intros", True))
            else ""
        )
    else:
        state["intro_path"] = ""

    state["paused"] = False
    return save_state(state)


def import_background(
    src_path: str | Path,
    theme_id: str | None = None,
    subfolder: str = "",
    activate: bool = True,
) -> Path:
    """Copy a user video or image into ~/.config/omarchy/backgrounds/<theme>/."""
    ensure_dirs()
    src = Path(src_path).expanduser().resolve()
    if not src.is_file():
        raise FileNotFoundError(f"Source file not found: {src}")
    if src.suffix.lower() not in ALL_MEDIA_EXTENSIONS:
        raise ValueError(
            f"Unsupported file format '{src.suffix}'. Supported: "
            + ", ".join(sorted(ALL_MEDIA_EXTENSIONS))
        )
    tid = theme_id or load_state().get("theme", "tokyo-night")
    dest_dir = get_theme_bg_dir(tid)
    if subfolder in ("intros", "loops"):
        dest_dir = dest_dir / subfolder
        dest_dir.mkdir(parents=True, exist_ok=True)
    dest = dest_dir / src.name
    if dest.resolve() != src.resolve():
        shutil.copy2(src, dest)
    if is_video_file(dest):
        generate_poster(dest)
    if activate and subfolder == "":
        apply_background(dest, theme_id=tid)
    return dest


def cycle_background(step: int = 1, theme_id: str | None = None) -> dict[str, Any]:
    state = load_state()
    tid = theme_id or state.get("theme", "tokyo-night")
    bgs = list_backgrounds(tid)
    if not bgs:
        return state
    paths = [b["path"] for b in bgs]
    cur = state.get("background", "")
    try:
        idx = paths.index(cur)
        nxt = paths[(idx + step) % len(paths)]
    except ValueError:
        nxt = paths[0]
    return apply_background(nxt, theme_id=tid)


def cycle_theme(step: int = 1) -> dict[str, Any]:
    state = load_state()
    themes = load_themes()
    ids = [t["id"] for t in themes]
    cur = state.get("theme", "tokyo-night")
    try:
        idx = ids.index(cur)
        nxt = ids[(idx + step) % len(ids)]
    except ValueError:
        nxt = ids[0]
    return apply_theme(nxt)


def get_player_pid() -> int | None:
    try:
        out = subprocess.run(
            ["pgrep", "-f", "omarchy-video-player.py"],
            capture_output=True,
            text=True,
            check=False,
        )
        for line in out.stdout.strip().splitlines():
            pid = int(line.strip())
            if pid != os.getpid():
                return pid
    except (OSError, ValueError):
        pass
    return None


def is_extension_enabled() -> bool:
    try:
        out = subprocess.run(
            ["gnome-extensions", "info", EXTENSION_UUID],
            capture_output=True,
            text=True,
            check=False,
        )
        return "ACTIVE" in out.stdout or "ENABLED" in out.stdout
    except OSError:
        return False


def ensure_video_player_running() -> bool:
    """Start the detached video player if not running (fallback when extension isn't active yet)."""
    if get_player_pid() is not None:
        return True
    player = Path.home() / ".local" / "share" / "omarchy-ubuntu" / "omarchy-video-player.py"
    if not player.is_file():
        player = Path(__file__).resolve().parent / "omarchy-video-player.py"
    if not player.is_file():
        return False
    try:
        subprocess.Popen(
            ["python3", str(player)],
            start_new_session=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        return True
    except OSError:
        return False


def stop_video_player() -> None:
    try:
        subprocess.run(
            ["pkill", "-TERM", "-f", "omarchy-video-player.py"],
            check=False,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
    except OSError:
        pass
