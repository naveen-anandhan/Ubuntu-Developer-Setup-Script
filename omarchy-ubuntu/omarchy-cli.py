#!/usr/bin/env python3
"""CLI tools for Omarchy Themes & Live Wallpaper on Ubuntu GNOME."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from omarchy_core import (
    BACKGROUNDS_DIR,
    apply_background,
    apply_theme,
    cycle_background,
    cycle_theme,
    get_player_pid,
    get_theme_bg_dir,
    import_background,
    is_extension_enabled,
    list_backgrounds,
    load_state,
    load_themes,
    save_state,
)


def _open_folder(path: Path) -> None:
    path.mkdir(parents=True, exist_ok=True)
    if shutil.which("xdg-open"):
        subprocess.Popen(["xdg-open", str(path)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    elif shutil.which("nautilus"):
        subprocess.Popen(["nautilus", str(path)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def _zenity_pick(title: str, rows: list[tuple[str, str, str]]) -> str:
    if not shutil.which("zenity"):
        return ""
    cmd = [
        "zenity",
        "--list",
        f"--title={title}",
        "--column=ID",
        "--column=Name",
        "--column=Info",
        "--hide-column=1",
        "--width=560",
        "--height=480",
    ]
    for r in rows:
        cmd.extend(r)
    res = subprocess.run(cmd, capture_output=True, text=True, check=False)
    return res.stdout.strip() if res.returncode == 0 else ""


def cmd_theme(args: list[str]) -> int:
    sub = args[0] if args else "list"
    state = load_state()

    if sub == "list":
        for t in load_themes():
            bgs = list_backgrounds(t["id"])
            vids = sum(1 for b in bgs if b["is_video"])
            mark = "*" if t["id"] == state.get("theme") else " "
            live = f" [{vids} live]" if vids else ""
            print(f"{mark} {t['id']:<18} {t['name']:<18} ({t['scheme']}){live}")
        return 0

    if sub == "current":
        print(state.get("theme", "tokyo-night"))
        return 0

    if sub == "set" and len(args) >= 2:
        new_state = apply_theme(args[1])
        print(f"Theme set to {new_state['theme']} -> {Path(new_state['background']).name if new_state.get('background') else 'none'}")
        return 0

    if sub == "next":
        new_state = cycle_theme(1)
        print(f"Theme: {new_state['theme']}")
        return 0

    if sub == "prev":
        new_state = cycle_theme(-1)
        print(f"Theme: {new_state['theme']}")
        return 0

    if sub == "menu":
        rows = []
        for t in load_themes():
            vids = sum(1 for b in list_backgrounds(t["id"]) if b["is_video"])
            tag = "LIVE · " if vids else ""
            active = " (active)" if t["id"] == state.get("theme") else ""
            rows.append((t["id"], f"{t['name']}{active}", f"{tag}{t['scheme']}"))
        pick = _zenity_pick("Omarchy Themes", rows)
        if pick:
            apply_theme(pick)
        return 0

    print("Usage: omarchy-theme [list|current|set <name>|next|prev|menu]")
    return 1


def cmd_bg(args: list[str]) -> int:
    sub = args[0] if args else "list"
    state = load_state()

    if sub == "list":
        show_all = "--all" in args
        items = list_backgrounds(state.get("theme"), include_all=show_all)
        for item in items:
            mark = "*" if item["path"] == state.get("background") else " "
            kind = "LIVE " if item["is_video"] else "IMAGE"
            print(f"{mark} [{kind}] {item['theme']:<16} {item['name']}")
        return 0

    if sub == "set" and len(args) >= 2:
        new_state = apply_background(args[1])
        kind = "live video" if new_state["is_video"] else "image"
        print(f"Background set ({kind}): {new_state['background']}")
        return 0

    if sub == "add" and len(args) >= 2:
        theme = args[2] if len(args) >= 3 else state.get("theme", "tokyo-night")
        dest = import_background(args[1], theme_id=theme, activate=True)
        print(f"Added & activated: {dest}")
        return 0

    if sub == "next":
        new_state = cycle_background(1)
        print(f"Background: {new_state.get('background', '')}")
        return 0

    if sub == "prev":
        new_state = cycle_background(-1)
        print(f"Background: {new_state.get('background', '')}")
        return 0

    if sub == "open":
        theme = args[1] if len(args) >= 2 else state.get("theme", "tokyo-night")
        target = BACKGROUNDS_DIR if theme == "--all" else get_theme_bg_dir(theme)
        _open_folder(target)
        print(f"Opened {target}")
        return 0

    if sub in ("pause", "resume", "toggle"):
        if sub == "pause":
            state["paused"] = True
        elif sub == "resume":
            state["paused"] = False
        else:
            state["paused"] = not bool(state.get("paused", False))
        save_state(state)
        print("Paused" if state["paused"] else "Playing")
        return 0

    if sub == "mute":
        state["muted"] = True
        save_state(state)
        print("Muted")
        return 0

    if sub == "unmute":
        state["muted"] = False
        save_state(state)
        print("Unmuted")
        return 0

    if sub == "menu":
        items = list_backgrounds(state.get("theme"))
        rows = [
            (
                b["path"],
                b["name"] + (" (active)" if b["path"] == state.get("background") else ""),
                "LIVE VIDEO" if b["is_video"] else "Still Image",
            )
            for b in items
        ]
        pick = _zenity_pick(f"Omarchy Backgrounds · {state.get('theme')}", rows)
        if pick:
            apply_background(pick)
        return 0

    if sub == "status":
        pid = get_player_pid()
        ext_ok = is_extension_enabled()
        print(f"Theme:     {state.get('theme')}")
        print(f"Wallpaper: {state.get('background') or '(none)'}")
        print(f"Mode:      {'LIVE VIDEO' if state.get('is_video') else 'STILL IMAGE'}")
        print(f"Enabled:   {state.get('video_enabled', True)}")
        print(f"Paused:    {state.get('paused', False)}")
        print(f"Muted:     {state.get('muted', True)}")
        print(f"Player:    {'running (pid ' + str(pid) + ')' if pid else 'stopped'}")
        print(f"Extension: {'active' if ext_ok else 'not enabled yet'}")
        return 0

    print("Usage: omarchy-bg [list [--all]|set <path>|add <path> [theme]|next|prev|open|pause|resume|toggle|mute|unmute|menu|status]")
    return 1


def main() -> int:
    prog = Path(sys.argv[0]).name
    args = sys.argv[1:]
    if prog == "omarchy-theme":
        return cmd_theme(args)
    if prog == "omarchy-bg":
        return cmd_bg(args)
    if args and args[0] == "theme":
        return cmd_theme(args[1:])
    if args and args[0] == "bg":
        return cmd_bg(args[1:])
    return cmd_bg(args)


if __name__ == "__main__":
    raise SystemExit(main())
