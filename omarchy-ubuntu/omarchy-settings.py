#!/usr/bin/env python3
"""Omarchy Themes & Live Wallpaper Settings App (GTK4 + Libadwaita) for Ubuntu GNOME."""

from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
gi.require_version("Gdk", "4.0")
gi.require_version("GdkPixbuf", "2.0")
from gi.repository import Adw, Gdk, GdkPixbuf, Gio, GLib, Gtk

from omarchy_core import (
    ALL_MEDIA_EXTENSIONS,
    BACKGROUNDS_DIR,
    EXTENSION_UUID,
    THEMES_DIR,
    VIDEO_EXTENSIONS,
    apply_background,
    apply_theme,
    cycle_background,
    ensure_video_player_running,
    generate_poster,
    get_player_pid,
    get_theme,
    get_theme_bg_dir,
    import_background,
    is_extension_enabled,
    list_backgrounds,
    load_state,
    load_themes,
    save_state,
    stop_video_player,
)

APP_CSS = b"""
.omarchy-card {
    border-radius: 14px;
    border: 1px solid alpha(@window_fg_color, 0.10);
    background-color: @card_bg_color;
    padding: 10px;
    transition: border-color 150ms ease, background-color 150ms ease;
}
.omarchy-card:hover {
    border-color: alpha(@accent_color, 0.55);
}
.omarchy-card-active {
    border: 2px solid @accent_color;
}
.omarchy-thumb {
    border-radius: 9px;
}
.omarchy-badge-live {
    background-color: #22c55e;
    color: #052e16;
    font-size: 10px;
    font-weight: 800;
    border-radius: 6px;
    padding: 2px 7px;
}
.omarchy-badge-mode {
    background-color: alpha(@window_fg_color, 0.12);
    color: @window_fg_color;
    font-size: 10px;
    font-weight: 700;
    border-radius: 6px;
    padding: 2px 6px;
}
.omarchy-badge-active {
    background-color: @accent_bg_color;
    color: @accent_fg_color;
    font-size: 10px;
    font-weight: 800;
    border-radius: 6px;
    padding: 2px 7px;
}
.omarchy-swatch {
    border-radius: 99px;
    min-width: 14px;
    min-height: 14px;
    border: 1px solid alpha(#ffffff, 0.22);
}
.omarchy-drop-banner {
    border: 2px dashed alpha(@accent_color, 0.45);
    border-radius: 14px;
    padding: 14px;
    background-color: alpha(@accent_color, 0.06);
}
.omarchy-mono {
    font-family: monospace;
    font-size: 12px;
}
"""


def make_swatch(hex_color: str) -> Gtk.DrawingArea:
    area = Gtk.DrawingArea()
    area.set_size_request(14, 14)
    area.add_css_class("omarchy-swatch")
    s = hex_color.lstrip("#")
    r, g, b = int(s[0:2], 16) / 255.0, int(s[2:4], 16) / 255.0, int(s[4:6], 16) / 255.0

    def _draw(_area, cr, width, height):
        cr.arc(width / 2, height / 2, min(width, height) / 2 - 1, 0, 6.283185)
        cr.set_source_rgb(r, g, b)
        cr.fill()

    area.set_draw_func(_draw)
    return area


def make_thumb_picture(image_path: str | Path, width: int = 240, height: int = 135) -> Gtk.Widget:
    p = Path(image_path) if image_path else None
    if p and p.is_file():
        try:
            pb = GdkPixbuf.Pixbuf.new_from_file_at_scale(str(p), width, height, True)
            tex = Gdk.Texture.new_for_pixbuf(pb)
            pic = Gtk.Picture.new_for_paintable(tex)
            pic.set_size_request(width, height)
            pic.set_content_fit(Gtk.ContentFit.COVER)
            pic.set_can_shrink(True)
            pic.add_css_class("omarchy-thumb")
            return pic
        except Exception:
            pass
    placeholder = Gtk.Box()
    placeholder.set_size_request(width, height)
    placeholder.add_css_class("omarchy-thumb")
    icon = Gtk.Image.new_from_icon_name("video-x-generic-symbolic")
    icon.set_pixel_size(32)
    icon.set_halign(Gtk.Align.CENTER)
    icon.set_valign(Gtk.Align.CENTER)
    icon.set_hexpand(True)
    icon.set_vexpand(True)
    placeholder.append(icon)
    return placeholder


class OmarchySettingsWindow(Adw.ApplicationWindow):
    def __init__(self, app: Adw.Application) -> None:
        super().__init__(application=app, title="Omarchy Themes & Live Wallpaper")
        self.set_default_size(980, 690)
        self.set_size_request(760, 520)

        self._show_all_bgs = False
        self._toast_overlay = Adw.ToastOverlay()
        self.set_content(self._toast_overlay)

        toolbar_view = Adw.ToolbarView()
        self._toast_overlay.set_child(toolbar_view)

        header = Adw.HeaderBar()
        self._stack = Adw.ViewStack()
        switcher = Adw.ViewSwitcher(stack=self._stack, policy=Adw.ViewSwitcherPolicy.WIDE)
        header.set_title_widget(switcher)

        next_btn = Gtk.Button(icon_name="media-skip-forward-symbolic", tooltip_text="Next Wallpaper")
        next_btn.connect("clicked", self._on_next_bg)
        header.pack_end(next_btn)

        add_btn = Gtk.Button(icon_name="list-add-symbolic", tooltip_text="Add Video or Image")
        add_btn.connect("clicked", self._on_add_media_clicked)
        header.pack_start(add_btn)

        toolbar_view.add_top_bar(header)
        toolbar_view.set_content(self._stack)

        # Pages
        self._themes_box = Gtk.FlowBox()
        self._bgs_box = Gtk.FlowBox()
        self._status_row_player = None
        self._status_row_ext = None
        self._status_row_active = None
        self._updating_switches = False

        self._stack.add_titled_with_icon(
            self._build_themes_page(), "themes", "Themes", "preferences-color-symbolic"
        )
        self._stack.add_titled_with_icon(
            self._build_backgrounds_page(), "backgrounds", "Backgrounds", "video-display-symbolic"
        )
        self._stack.add_titled_with_icon(
            self._build_engine_page(), "engine", "Live Engine", "preferences-system-symbolic"
        )
        self._stack.add_titled_with_icon(
            self._build_shortcuts_page(), "shortcuts", "Shortcuts", "preferences-desktop-keyboard-shortcuts-symbolic"
        )

        # Drag-and-drop support onto the whole window
        drop = Gtk.DropTarget.new(Gdk.FileList, Gdk.DragAction.COPY)
        drop.connect("drop", self._on_files_dropped)
        self.add_controller(drop)

        self._refresh_all()
        GLib.timeout_add(2500, self._periodic_status_refresh)

    def _toast(self, message: str) -> None:
        self._toast_overlay.add_toast(Adw.Toast.new(message))

    def _build_themes_page(self) -> Gtk.Widget:
        scroll = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER)
        clamp = Adw.Clamp(maximum_size=1100, tightening_threshold=700)
        outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        outer.set_margin_top(18)
        outer.set_margin_bottom(24)
        outer.set_margin_start(18)
        outer.set_margin_end(18)

        intro = Gtk.Label(
            label="Pick an Omarchy theme to update Ubuntu colors, accent, dock tint, Ptyxis terminal palette, and wallpaper.",
            xalign=0,
            wrap=True,
        )
        intro.add_css_class("dim-label")
        outer.append(intro)

        self._themes_box.set_valign(Gtk.Align.START)
        self._themes_box.set_selection_mode(Gtk.SelectionMode.NONE)
        self._themes_box.set_max_children_per_line(3)
        self._themes_box.set_min_children_per_line(2)
        self._themes_box.set_row_spacing(14)
        self._themes_box.set_column_spacing(14)
        self._themes_box.set_homogeneous(True)
        outer.append(self._themes_box)

        clamp.set_child(outer)
        scroll.set_child(clamp)
        return scroll

    def _build_backgrounds_page(self) -> Gtk.Widget:
        scroll = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER)
        clamp = Adw.Clamp(maximum_size=1100, tightening_threshold=700)
        outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        outer.set_margin_top(18)
        outer.set_margin_bottom(24)
        outer.set_margin_start(18)
        outer.set_margin_end(18)

        # Action banner with drag-drop hint
        banner = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        banner.add_css_class("omarchy-drop-banner")
        banner_text = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3, hexpand=True)
        t1 = Gtk.Label(label="Drop a video (.mp4, .webm, .mkv, .mov, .gif) or image here", xalign=0)
        t1.add_css_class("heading")
        self._bg_folder_label = Gtk.Label(label="", xalign=0, ellipsize=3)
        self._bg_folder_label.add_css_class("dim-label")
        self._bg_folder_label.add_css_class("omarchy-mono")
        banner_text.append(t1)
        banner_text.append(self._bg_folder_label)
        banner.append(banner_text)

        open_btn = Gtk.Button(label="Open Folder", valign=Gtk.Align.CENTER)
        open_btn.connect("clicked", self._on_open_bg_folder)
        banner.append(open_btn)

        add_btn = Gtk.Button(label="+ Add Video / Image", valign=Gtk.Align.CENTER)
        add_btn.add_css_class("suggested-action")
        add_btn.connect("clicked", self._on_add_media_clicked)
        banner.append(add_btn)
        outer.append(banner)

        # Filter bar
        filter_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        self._bgs_heading = Gtk.Label(label="Theme Backgrounds", xalign=0, hexpand=True)
        self._bgs_heading.add_css_class("title-4")
        filter_row.append(self._bgs_heading)

        all_switch_label = Gtk.Label(label="Show all themes")
        all_switch_label.add_css_class("dim-label")
        all_switch = Gtk.Switch(valign=Gtk.Align.CENTER)
        all_switch.connect("state-set", self._on_toggle_all_bgs)
        filter_row.append(all_switch_label)
        filter_row.append(all_switch)
        outer.append(filter_row)

        self._bgs_box.set_valign(Gtk.Align.START)
        self._bgs_box.set_selection_mode(Gtk.SelectionMode.NONE)
        self._bgs_box.set_max_children_per_line(3)
        self._bgs_box.set_min_children_per_line(2)
        self._bgs_box.set_row_spacing(14)
        self._bgs_box.set_column_spacing(14)
        self._bgs_box.set_homogeneous(True)
        outer.append(self._bgs_box)

        clamp.set_child(outer)
        scroll.set_child(clamp)
        return scroll

    def _build_engine_page(self) -> Gtk.Widget:
        page = Adw.PreferencesPage()

        # Live status group
        status_group = Adw.PreferencesGroup(title="Live Wallpaper Status")
        self._status_row_active = Adw.ActionRow(title="Active Wallpaper", subtitle="—")
        status_group.add(self._status_row_active)

        self._status_row_player = Adw.ActionRow(title="Video Player Process", subtitle="Checking…")
        restart_btn = Gtk.Button(label="Restart Player", valign=Gtk.Align.CENTER)
        restart_btn.connect("clicked", self._on_restart_player)
        self._status_row_player.add_suffix(restart_btn)
        status_group.add(self._status_row_player)

        self._status_row_ext = Adw.ActionRow(title="GNOME Shell Extension", subtitle="Checking…")
        enable_btn = Gtk.Button(label="Enable Extension", valign=Gtk.Align.CENTER)
        enable_btn.connect("clicked", self._on_enable_extension)
        self._status_row_ext.add_suffix(enable_btn)
        status_group.add(self._status_row_ext)
        page.add(status_group)

        # Playback controls
        play_group = Adw.PreferencesGroup(title="Video Engine Controls")

        self._sw_video = Adw.SwitchRow(
            title="Enable Live Video Wallpaper",
            subtitle="Play videos behind desktop icons and windows",
        )
        self._sw_video.connect("notify::active", lambda r, _: self._set_state_key("video_enabled", r.get_active()))
        play_group.add(self._sw_video)

        self._sw_paused = Adw.SwitchRow(
            title="Pause Playback",
            subtitle="Freeze the current live wallpaper frame",
        )
        self._sw_paused.connect("notify::active", lambda r, _: self._set_state_key("paused", r.get_active()))
        play_group.add(self._sw_paused)

        self._sw_muted = Adw.SwitchRow(
            title="Mute Audio",
            subtitle="Silence audio tracks on desktop videos",
        )
        self._sw_muted.connect("notify::active", lambda r, _: self._set_state_key("muted", r.get_active()))
        play_group.add(self._sw_muted)

        vol_row = Adw.ActionRow(title="Volume", subtitle="Applies when audio is unmuted")
        self._vol_scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0.0, 1.0, 0.05)
        self._vol_scale.set_size_request(180, -1)
        self._vol_scale.set_valign(Gtk.Align.CENTER)
        self._vol_scale.connect("value-changed", lambda s: self._set_state_key("volume", float(s.get_value())))
        vol_row.add_suffix(self._vol_scale)
        play_group.add(vol_row)

        self._sw_fs = Adw.SwitchRow(
            title="Pause on Fullscreen",
            subtitle="Automatically pause video when a window is fullscreen",
        )
        self._sw_fs.connect(
            "notify::active", lambda r, _: self._set_state_key("pause_on_fullscreen", r.get_active())
        )
        play_group.add(self._sw_fs)

        self._sw_intros = Adw.SwitchRow(
            title="Play Intro Animations",
            subtitle="Play matching clips from intros/ when switching themes",
        )
        self._sw_intros.connect("notify::active", lambda r, _: self._set_state_key("play_intros", r.get_active()))
        play_group.add(self._sw_intros)

        scale_model = Gtk.StringList.new(["cover", "contain", "fill"])
        self._scaling_row = Adw.ComboRow(title="Video Scaling Mode", model=scale_model)
        self._scaling_row.connect(
            "notify::selected",
            lambda r, _: self._set_state_key("scaling", ["cover", "contain", "fill"][r.get_selected()]),
        )
        play_group.add(self._scaling_row)
        page.add(play_group)

        # Desktop theming
        theme_group = Adw.PreferencesGroup(title="Ubuntu Desktop Integration")
        self._sw_dock = Adw.SwitchRow(
            title="Tint Ubuntu Dock",
            subtitle="Match dock background and running-dot accent to the active theme",
        )
        self._sw_dock.connect("notify::active", lambda r, _: self._set_state_key("apply_dock_theme", r.get_active()))
        theme_group.add(self._sw_dock)

        self._sw_term = Adw.SwitchRow(
            title="Sync Ptyxis Terminal Palette",
            subtitle="Generate ~/.local/share/org.gnome.Ptyxis/palettes/omarchy.palette",
        )
        self._sw_term.connect(
            "notify::active", lambda r, _: self._set_state_key("apply_terminal_palette", r.get_active())
        )
        theme_group.add(self._sw_term)

        self._sw_gtk = Adw.SwitchRow(
            title="Custom GTK4 Accent CSS",
            subtitle="Override @accent_color inside ~/.config/gtk-4.0/gtk.css (subtle)",
        )
        self._sw_gtk.connect("notify::active", lambda r, _: self._set_state_key("apply_gtk_accent", r.get_active()))
        theme_group.add(self._sw_gtk)
        page.add(theme_group)

        return page

    def _build_shortcuts_page(self) -> Gtk.Widget:
        page = Adw.PreferencesPage()

        dirs = Adw.PreferencesGroup(
            title="Omarchy Directory Layout",
            description="Drop any video or image inside a theme folder and it appears immediately in Backgrounds.",
        )
        for title, path in (
            ("Active Theme Folder", "~/.config/omarchy/themes/"),
            ("Backgrounds & Live Videos", "~/.config/omarchy/backgrounds/<theme>/"),
            ("One-shot Intro Clips", "~/.config/omarchy/backgrounds/<theme>/intros/<name>.mp4"),
            ("Looping Motion Variants", "~/.config/omarchy/backgrounds/<theme>/loops/<name>.mp4"),
            ("Generated Color Palettes", "~/.config/omarchy/current/theme/"),
        ):
            row = Adw.ActionRow(title=title, subtitle=path)
            copy_btn = Gtk.Button(icon_name="edit-copy-symbolic", valign=Gtk.Align.CENTER, tooltip_text="Copy path")
            copy_btn.connect("clicked", lambda _b, p=path: self._copy_text(p))
            row.add_suffix(copy_btn)
            dirs.add(row)
        page.add(dirs)

        cmds = Adw.PreferencesGroup(
            title="CLI Commands & Optional Shortcuts",
            description="Bind these in Ubuntu Settings → Keyboard → Custom Shortcuts for authentic Omarchy hotkeys.",
        )
        for title, cmd in (
            ("Theme Picker Popup (Super+Ctrl+T)", "omarchy-theme menu"),
            ("Next Wallpaper / Video (Super+Ctrl+W)", "omarchy-bg next"),
            ("Set Any Video as Wallpaper", "omarchy-bg add /path/to/video.mp4"),
            ("Pause / Resume Video", "omarchy-bg toggle"),
            ("Open Backgrounds Folder", "omarchy-bg open"),
        ):
            row = Adw.ActionRow(title=title, subtitle=cmd)
            copy_btn = Gtk.Button(icon_name="edit-copy-symbolic", valign=Gtk.Align.CENTER, tooltip_text="Copy command")
            copy_btn.connect("clicked", lambda _b, c=cmd: self._copy_text(c))
            row.add_suffix(copy_btn)
            cmds.add(row)
        page.add(cmds)

        return page

    def _copy_text(self, text: str) -> None:
        clip = Gdk.Display.get_default().get_clipboard()
        clip.set(text)
        self._toast(f"Copied: {text}")

    def _set_state_key(self, key: str, value) -> None:
        if self._updating_switches:
            return
        state = load_state()
        state[key] = value
        save_state(state)
        if key in ("apply_dock_theme", "apply_terminal_palette", "apply_gtk_accent"):
            apply_theme(state.get("theme", "tokyo-night"), background_path=state.get("background") or None)
        if key == "video_enabled":
            if value and state.get("is_video"):
                ensure_video_player_running()
            elif not value:
                stop_video_player()
        self._refresh_status()

    def _refresh_all(self) -> None:
        self._refresh_themes()
        self._refresh_backgrounds()
        self._refresh_engine_controls()
        self._refresh_status()

    def _refresh_themes(self) -> None:
        while (child := self._themes_box.get_first_child()) is not None:
            self._themes_box.remove(child)

        state = load_state()
        active_id = state.get("theme", "tokyo-night")
        for theme in load_themes():
            tid = theme["id"]
            is_active = tid == active_id
            bgs = list_backgrounds(tid)
            live_count = sum(1 for b in bgs if b["is_video"])
            preview = THEMES_DIR / tid / "preview.png"
            if not preview.is_file() and bgs:
                preview = Path(generate_poster(bgs[0]["path"], width=480) or "")

            card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
            card.add_css_class("omarchy-card")
            if is_active:
                card.add_css_class("omarchy-card-active")

            card.append(make_thumb_picture(preview, 260, 146))

            title_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
            name_lbl = Gtk.Label(label=theme["name"], xalign=0, hexpand=True)
            name_lbl.add_css_class("heading")
            title_row.append(name_lbl)

            if live_count > 0:
                live_badge = Gtk.Label(label=f"LIVE ×{live_count}")
                live_badge.add_css_class("omarchy-badge-live")
                title_row.append(live_badge)
            mode_badge = Gtk.Label(label=theme.get("scheme", "dark").upper())
            mode_badge.add_css_class("omarchy-badge-mode")
            title_row.append(mode_badge)
            card.append(title_row)

            # Color swatches + apply button
            bot = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=5)
            for key in ("bg", "surface", "accent", "accent2", "accent3", "warm"):
                if key in theme:
                    bot.append(make_swatch(theme[key]))
            spacer = Gtk.Box(hexpand=True)
            bot.append(spacer)

            btn = Gtk.Button(label="Active" if is_active else "Apply")
            if is_active:
                btn.add_css_class("omarchy-badge-active")
            else:
                btn.add_css_class("flat")
            btn.connect("clicked", lambda _b, t=tid: self._on_apply_theme(t))
            bot.append(btn)
            card.append(bot)

            click = Gtk.GestureClick.new()
            click.connect("released", lambda _g, _n, _x, _y, t=tid: self._on_apply_theme(t))
            card.add_controller(click)

            self._themes_box.append(card)

    def _refresh_backgrounds(self) -> None:
        while (child := self._bgs_box.get_first_child()) is not None:
            self._bgs_box.remove(child)

        state = load_state()
        tid = state.get("theme", "tokyo-night")
        active_bg = state.get("background", "")
        self._bg_folder_label.set_text(str(get_theme_bg_dir(tid)))
        self._bgs_heading.set_text("All Omarchy Backgrounds" if self._show_all_bgs else f"{get_theme(tid)['name']} Backgrounds")

        items = list_backgrounds(tid, include_all=self._show_all_bgs)
        for item in items:
            is_active = item["path"] == active_bg
            poster = generate_poster(item["path"], width=480) if item["is_video"] else item["path"]

            card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
            card.add_css_class("omarchy-card")
            if is_active:
                card.add_css_class("omarchy-card-active")

            card.append(make_thumb_picture(poster, 260, 146))

            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
            lbl = Gtk.Label(label=item["name"], xalign=0, hexpand=True, ellipsize=3)
            lbl.add_css_class("heading")
            row.append(lbl)
            if item["is_video"]:
                b = Gtk.Label(label="LIVE")
                b.add_css_class("omarchy-badge-live")
                row.append(b)
            card.append(row)

            bot = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
            size_mb = item["size_bytes"] / (1024 * 1024)
            meta = Gtk.Label(label=f"{item['theme']} · {size_mb:.1f} MB", xalign=0, hexpand=True)
            meta.add_css_class("dim-label")
            meta.add_css_class("caption")
            bot.append(meta)

            if not item.get("is_builtin"):
                del_btn = Gtk.Button(icon_name="user-trash-symbolic", tooltip_text="Delete file")
                del_btn.add_css_class("flat")
                del_btn.connect("clicked", lambda _b, p=item["path"]: self._on_delete_bg(p))
                bot.append(del_btn)

            use_btn = Gtk.Button(label="Active" if is_active else "Use")
            if is_active:
                use_btn.add_css_class("omarchy-badge-active")
            else:
                use_btn.add_css_class("flat")
            use_btn.connect("clicked", lambda _b, it=item: self._on_apply_bg(it["path"], it["theme"]))
            bot.append(use_btn)
            card.append(bot)

            self._bgs_box.append(card)

    def _refresh_engine_controls(self) -> None:
        state = load_state()
        self._updating_switches = True
        try:
            self._sw_video.set_active(bool(state.get("video_enabled", True)))
            self._sw_paused.set_active(bool(state.get("paused", False)))
            self._sw_muted.set_active(bool(state.get("muted", True)))
            self._vol_scale.set_value(float(state.get("volume", 0.0)))
            self._sw_fs.set_active(bool(state.get("pause_on_fullscreen", True)))
            self._sw_intros.set_active(bool(state.get("play_intros", True)))
            self._sw_dock.set_active(bool(state.get("apply_dock_theme", True)))
            self._sw_term.set_active(bool(state.get("apply_terminal_palette", True)))
            self._sw_gtk.set_active(bool(state.get("apply_gtk_accent", False)))
            scaling = state.get("scaling", "cover")
            self._scaling_row.set_selected({"cover": 0, "contain": 1, "fill": 2}.get(scaling, 0))
        finally:
            self._updating_switches = False

    def _refresh_status(self) -> None:
        state = load_state()
        bg = state.get("background", "")
        mode = "LIVE VIDEO" if state.get("is_video") else "Still Image"
        self._status_row_active.set_subtitle(f"{state.get('theme')} · {Path(bg).name if bg else 'none'} ({mode})")

        pid = get_player_pid()
        self._status_row_player.set_subtitle(f"Running (PID {pid})" if pid else "Stopped")

        ext_ok = is_extension_enabled()
        self._status_row_ext.set_subtitle(
            f"Active ({EXTENSION_UUID})"
            if ext_ok
            else "Not enabled yet — click Enable Extension (log out/in if first install)"
        )

    def _periodic_status_refresh(self) -> bool:
        self._refresh_status()
        return GLib.SOURCE_CONTINUE

    def _on_apply_theme(self, theme_id: str) -> None:
        try:
            new_state = apply_theme(theme_id)
            if new_state.get("is_video") and new_state.get("video_enabled", True):
                ensure_video_player_running()
            self._refresh_all()
            self._toast(f"Applied theme: {get_theme(theme_id)['name']}")
        except Exception as e:
            self._toast(f"Error: {e}")

    def _on_apply_bg(self, path: str, theme_id: str) -> None:
        try:
            new_state = apply_background(path, theme_id=theme_id)
            if new_state.get("is_video") and new_state.get("video_enabled", True):
                ensure_video_player_running()
            self._refresh_all()
            self._toast(f"Wallpaper set: {Path(path).name}")
        except Exception as e:
            self._toast(f"Error: {e}")

    def _on_delete_bg(self, path: str) -> None:
        p = Path(path)
        if p.is_file():
            p.unlink()
            self._refresh_backgrounds()
            self._toast(f"Removed {p.name}")

    def _on_next_bg(self, _btn) -> None:
        new_state = cycle_background(1)
        if new_state.get("is_video") and new_state.get("video_enabled", True):
            ensure_video_player_running()
        self._refresh_all()
        self._toast(f"Switched to {Path(new_state.get('background', '')).name}")

    def _on_toggle_all_bgs(self, _sw, state: bool) -> bool:
        self._show_all_bgs = bool(state)
        self._refresh_backgrounds()
        return False

    def _on_open_bg_folder(self, _btn) -> None:
        state = load_state()
        folder = get_theme_bg_dir(state.get("theme", "tokyo-night"))
        if shutil.which("xdg-open"):
            subprocess.Popen(["xdg-open", str(folder)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def _on_add_media_clicked(self, _btn) -> None:
        dialog = Gtk.FileDialog(title="Add Video or Image Wallpaper")
        filt = Gtk.FileFilter()
        filt.set_name("Videos & Images")
        for ext in sorted(ALL_MEDIA_EXTENSIONS):
            filt.add_pattern(f"*{ext}")
            filt.add_pattern(f"*{ext.upper()}")
        filters = Gio.ListStore.new(Gtk.FileFilter)
        filters.append(filt)
        dialog.set_filters(filters)
        dialog.open_multiple(self, None, self._on_files_picked)

    def _on_files_picked(self, dialog, result) -> None:
        try:
            files = dialog.open_multiple_finish(result)
        except GLib.Error:
            return
        state = load_state()
        tid = state.get("theme", "tokyo-night")
        added = 0
        for i in range(files.get_n_items()):
            f = files.get_item(i)
            path = f.get_path()
            if path:
                try:
                    import_background(path, theme_id=tid, activate=(i == 0))
                    added += 1
                except Exception as e:
                    self._toast(f"Import failed: {e}")
        if added:
            ensure_video_player_running()
            self._refresh_all()
            self._toast(f"Imported {added} file(s) into {tid}")

    def _on_files_dropped(self, _target, value, _x, _y) -> bool:
        state = load_state()
        tid = state.get("theme", "tokyo-night")
        try:
            files = value.get_files()
        except Exception:
            return False
        added = 0
        for gf in files:
            path = gf.get_path()
            if path and Path(path).suffix.lower() in ALL_MEDIA_EXTENSIONS:
                try:
                    import_background(path, theme_id=tid, activate=(added == 0))
                    added += 1
                except Exception as e:
                    self._toast(f"Import failed: {e}")
        if added:
            ensure_video_player_running()
            self._refresh_all()
            self._toast(f"Dropped & activated {added} file(s) in {tid}!")
            return True
        return False

    def _on_restart_player(self, _btn) -> None:
        stop_video_player()
        GLib.timeout_add(350, lambda: (ensure_video_player_running(), self._refresh_status(), False)[2])
        self._toast("Restarting live wallpaper player…")

    def _on_enable_extension(self, _btn) -> None:
        try:
            r = subprocess.run(
                ["gnome-extensions", "enable", EXTENSION_UUID],
                capture_output=True,
                text=True,
                check=False,
            )
            if r.returncode == 0:
                self._toast("Extension enabled!")
            else:
                self._toast("Log out & log back in once, then enable 'Omarchy Themes & Live Wallpaper' in Extensions.")
        except OSError as e:
            self._toast(f"Failed: {e}")
        self._refresh_status()


class OmarchySettingsApp(Adw.Application):
    def __init__(self) -> None:
        super().__init__(application_id="org.omarchy.Settings", flags=Gio.ApplicationFlags.DEFAULT_FLAGS)

    def do_activate(self) -> None:
        provider = Gtk.CssProvider()
        provider.load_from_data(APP_CSS)
        display = Gdk.Display.get_default()
        if display is not None:
            Gtk.StyleContext.add_provider_for_display(
                display, provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION
            )
        win = self.props.active_window
        if not win:
            win = OmarchySettingsWindow(self)
        win.present()


def main() -> int:
    app = OmarchySettingsApp()
    return app.run(sys.argv)


if __name__ == "__main__":
    raise SystemExit(main())
