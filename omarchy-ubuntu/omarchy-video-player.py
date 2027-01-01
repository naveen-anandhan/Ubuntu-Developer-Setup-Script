#!/usr/bin/env python3
"""Out-of-process GTK4 + GStreamer live video wallpaper player for Omarchy on Ubuntu GNOME."""

from __future__ import annotations

import json
import signal
import sys
from pathlib import Path

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
from gi.repository import Gdk, Gio, GLib, Gtk

try:
    gi.require_version("GLibUnix", "2.0")
    from gi.repository import GLibUnix
except Exception:
    GLibUnix = None

STATE_FILE = Path.home() / ".config" / "omarchy" / "current" / "state.json"
APP_ID = "org.omarchy.VideoWallpaper"
VIDEO_EXTENSIONS = {".mp4", ".webm", ".mkv", ".mov", ".avi", ".m4v", ".gif"}

SCALING_MAP = {
    "cover": Gtk.ContentFit.COVER,
    "contain": Gtk.ContentFit.CONTAIN,
    "fill": Gtk.ContentFit.FILL,
    "scale-down": Gtk.ContentFit.SCALE_DOWN,
}


def load_state() -> dict:
    if not STATE_FILE.exists():
        return {}
    try:
        data = json.loads(STATE_FILE.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


class MonitorWallpaperWindow(Gtk.ApplicationWindow):
    def __init__(self, app: Gtk.Application, monitor_index: int, monitor: Gdk.Monitor) -> None:
        super().__init__(application=app, title=f"OmarchyVideoWallpaper:{monitor_index}")
        self.monitor_index = monitor_index
        self.monitor = monitor
        self._current_path = ""
        self._is_intro = False
        self._loop = True
        self._paused = False
        self._muted = True
        self._volume = 0.0
        self._on_intro_finished = None
        self._ended_handler = 0
        self._error_handler = 0
        self._restart_idle_id = 0
        self._watchdog_id = 0
        self._last_ts = -1
        self._stall_ticks = 0
        self._recovery_attempts = 0

        self.set_decorated(False)
        self.set_resizable(True)
        self.set_can_focus(False)
        self.set_focusable(False)

        geom = monitor.get_geometry()
        self.set_default_size(max(640, geom.width), max(360, geom.height))

        self.picture = Gtk.Picture()
        self.picture.set_can_shrink(True)
        self.picture.set_content_fit(Gtk.ContentFit.COVER)
        self.picture.set_hexpand(True)
        self.picture.set_vexpand(True)
        self.set_child(self.picture)

        self.media_file: Gtk.MediaFile | None = None

    def set_scaling(self, scaling: str) -> None:
        fit = SCALING_MAP.get(scaling, Gtk.ContentFit.COVER)
        self.picture.set_content_fit(fit)

    def _clear_media(self) -> None:
        if self._restart_idle_id:
            GLib.source_remove(self._restart_idle_id)
            self._restart_idle_id = 0
        if self._watchdog_id:
            GLib.source_remove(self._watchdog_id)
            self._watchdog_id = 0
        self._last_ts = -1
        self._stall_ticks = 0
        if self.media_file is not None:
            if self._ended_handler:
                self.media_file.disconnect(self._ended_handler)
                self._ended_handler = 0
            if self._error_handler:
                self.media_file.disconnect(self._error_handler)
                self._error_handler = 0
            self.media_file.set_playing(False)
            self.media_file.clear()
            self.media_file = None
        self.picture.set_paintable(None)

    def _schedule_loop_restart(self) -> None:
        if self._restart_idle_id or not self._loop or self._is_intro or self._paused:
            return
        self._restart_idle_id = GLib.idle_add(self._restart_loop)

    def _restart_loop(self) -> bool:
        self._restart_idle_id = 0
        if self.media_file is not None and self._loop and not self._is_intro and not self._paused:
            self._last_ts = -1
            self._stall_ticks = 0
            self.media_file.seek(0)
            self.media_file.set_playing(True)
        return GLib.SOURCE_REMOVE

    def _check_playback_health(self) -> bool:
        mf = self.media_file
        if mf is None or not self._loop or self._is_intro or self._paused:
            self._last_ts = -1
            self._stall_ticks = 0
            return GLib.SOURCE_CONTINUE

        if mf.get_error() is not None:
            if self._recovery_attempts < 5 and self._current_path:
                self._recovery_attempts += 1
                sys.stderr.write(
                    f"[omarchy-player] Recovering {self._current_path} from error (attempt {self._recovery_attempts})\n"
                )
                sys.stderr.flush()
                self.load_video(
                    self._current_path,
                    muted=self._muted,
                    volume=self._volume,
                    loop=self._loop,
                    paused=self._paused,
                    is_intro=self._is_intro,
                    on_intro_finished=self._on_intro_finished,
                    force_reload=True,
                )
                return GLib.SOURCE_REMOVE
            return GLib.SOURCE_CONTINUE

        if mf.get_ended():
            self._schedule_loop_restart()
            return GLib.SOURCE_CONTINUE

        if not mf.get_playing():
            mf.set_playing(True)

        ts = mf.get_timestamp()
        if mf.get_duration() > 0 and ts == self._last_ts:
            self._stall_ticks += 1
            if self._stall_ticks == 2:
                mf.seek(0)
                mf.set_playing(True)
            elif self._stall_ticks >= 4 and self._recovery_attempts < 5 and self._current_path:
                self._recovery_attempts += 1
                sys.stderr.write(
                    f"[omarchy-player] Reloading stalled video {self._current_path} (attempt {self._recovery_attempts})\n"
                )
                sys.stderr.flush()
                self.load_video(
                    self._current_path,
                    muted=self._muted,
                    volume=self._volume,
                    loop=self._loop,
                    paused=self._paused,
                    is_intro=self._is_intro,
                    on_intro_finished=self._on_intro_finished,
                    force_reload=True,
                )
                return GLib.SOURCE_REMOVE
        else:
            if ts > 0 and self._last_ts >= 0 and ts != self._last_ts:
                self._recovery_attempts = 0
            self._last_ts = ts
            self._stall_ticks = 0

        return GLib.SOURCE_CONTINUE

    def load_video(
        self,
        path: str,
        *,
        muted: bool = True,
        volume: float = 0.0,
        loop: bool = True,
        paused: bool = False,
        is_intro: bool = False,
        on_intro_finished=None,
        force_reload: bool = False,
    ) -> None:
        if (
            not force_reload
            and path == self._current_path
            and self.media_file is not None
            and is_intro == self._is_intro
            and loop == self._loop
        ):
            self.update_playback(muted=muted, volume=volume, paused=paused)
            return

        p = Path(path)
        if not p.is_file():
            sys.stderr.write(f"[omarchy-player] Missing video: {path}\n")
            return

        if path != self._current_path:
            self._recovery_attempts = 0

        self._clear_media()
        self._current_path = path
        self._is_intro = is_intro
        self._loop = loop
        self._paused = paused
        self._muted = muted
        self._volume = volume
        self._on_intro_finished = on_intro_finished

        gfile = Gio.File.new_for_path(str(p.resolve()))
        mf = Gtk.MediaFile.new_for_file(gfile)
        # Always disable GTK's built-in looping: on GTK 4.22 / GStreamer 1.28,
        # GtkGstMediaFileBuiltin.set_loop(True) freezes permanently at EOS.
        # We loop manually on notify::ended via seek(0) + set_playing(True).
        mf.set_loop(False)
        # Only primary monitor plays audio to avoid echo across multiple monitors
        effective_muted = muted if self.monitor_index == 0 else True
        mf.set_muted(effective_muted)
        mf.set_volume(max(0.0, min(1.0, float(volume))))

        def _on_error(_m, _pspec):
            err = mf.get_error()
            if err is not None:
                sys.stderr.write(f"[omarchy-player] Playback error for {path}: {err.message}\n")
                sys.stderr.flush()

        def _on_ended(_m, _pspec):
            if mf is not self.media_file or not mf.get_ended():
                return
            if self._is_intro and callable(on_intro_finished):
                on_intro_finished()
            elif self._loop and not self._paused:
                self._schedule_loop_restart()

        self._error_handler = mf.connect("notify::error", _on_error)
        self._ended_handler = mf.connect("notify::ended", _on_ended)

        self.media_file = mf
        self.picture.set_paintable(mf)
        mf.set_playing(not paused)

        if self._loop and not self._is_intro:
            self._watchdog_id = GLib.timeout_add_seconds(3, self._check_playback_health)

    def update_playback(self, *, muted: bool, volume: float, paused: bool) -> None:
        if self.media_file is None:
            return
        self._muted = muted
        self._volume = volume
        self._paused = paused
        if paused:
            if self._restart_idle_id:
                GLib.source_remove(self._restart_idle_id)
                self._restart_idle_id = 0
            self._last_ts = -1
            self._stall_ticks = 0
        elif self._loop and not self._is_intro and self.media_file.get_ended():
            self.media_file.seek(0)
        effective_muted = muted if self.monitor_index == 0 else True
        self.media_file.set_muted(effective_muted)
        self.media_file.set_volume(max(0.0, min(1.0, float(volume))))
        self.media_file.set_playing(not paused)

    def shutdown(self) -> None:
        self._clear_media()
        self.close()


class OmarchyVideoWallpaperApp(Gtk.Application):
    def __init__(self, cli_video: str = "", cli_once: bool = False) -> None:
        super().__init__(application_id=APP_ID, flags=Gio.ApplicationFlags.NON_UNIQUE)
        self.cli_video = cli_video
        self.cli_once = cli_once
        self.windows_by_monitor: list[MonitorWallpaperWindow] = []
        self._monitor_sub = None
        self._state_monitor = None
        self._debounce_id = 0
        self._external_paused = False
        self._intro_done_for = ""
        self._monitors_list = None

    def _install_css(self) -> None:
        provider = Gtk.CssProvider()
        provider.load_from_data(b"window, picture { background-color: #000000; margin: 0; padding: 0; }")
        display = Gdk.Display.get_default()
        if display is not None:
            Gtk.StyleContext.add_provider_for_display(
                display, provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION
            )

    def do_activate(self) -> None:
        self._install_css()
        display = Gdk.Display.get_default()
        if display is None:
            sys.stderr.write("[omarchy-player] No display available.\n")
            self.quit()
            return

        self._monitors_list = display.get_monitors()
        self._monitors_list.connect("items-changed", lambda *_: self._rebuild_windows())
        self._rebuild_windows()

        # Watch ~/.config/omarchy/current/state.json for live updates
        if not self.cli_video:
            STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
            gfile = Gio.File.new_for_path(str(STATE_FILE))
            try:
                self._state_monitor = gfile.monitor_file(Gio.FileMonitorFlags.NONE, None)
                self._state_monitor.connect("changed", self._on_state_changed)
            except GLib.Error as e:
                sys.stderr.write(f"[omarchy-player] Monitor warning: {e.message}\n")

        add_unix_sig = GLibUnix.signal_add if GLibUnix is not None else GLib.unix_signal_add
        add_unix_sig(GLib.PRIORITY_DEFAULT, signal.SIGUSR1, self._on_sig_pause)
        add_unix_sig(GLib.PRIORITY_DEFAULT, signal.SIGUSR2, self._on_sig_resume)
        add_unix_sig(GLib.PRIORITY_DEFAULT, signal.SIGTERM, self._on_sig_quit)
        add_unix_sig(GLib.PRIORITY_DEFAULT, signal.SIGINT, self._on_sig_quit)

        self._apply_current_state()

    def _on_sig_pause(self) -> bool:
        self._external_paused = True
        self._apply_current_state()
        return GLib.SOURCE_CONTINUE

    def _on_sig_resume(self) -> bool:
        self._external_paused = False
        self._apply_current_state()
        return GLib.SOURCE_CONTINUE

    def _on_sig_quit(self) -> bool:
        self._shutdown_all()
        self.quit()
        return GLib.SOURCE_REMOVE

    def _on_state_changed(self, *_args) -> None:
        if self._debounce_id:
            GLib.source_remove(self._debounce_id)
        self._debounce_id = GLib.timeout_add(120, self._debounced_reload)

    def _debounced_reload(self) -> bool:
        self._debounce_id = 0
        self._apply_current_state()
        return GLib.SOURCE_REMOVE

    def _rebuild_windows(self) -> None:
        for w in self.windows_by_monitor:
            w.shutdown()
        self.windows_by_monitor = []

        if self._monitors_list is None:
            return
        n = self._monitors_list.get_n_items()
        for i in range(max(1, n)):
            mon = self._monitors_list.get_item(i)
            if mon is None:
                continue
            win = MonitorWallpaperWindow(self, i, mon)
            win.present()
            self.windows_by_monitor.append(win)

        if self.windows_by_monitor:
            self._apply_current_state()

    def _apply_current_state(self) -> None:
        if self.cli_video:
            path = self.cli_video
            loop = not self.cli_once
            for win in self.windows_by_monitor:
                win.load_video(
                    path,
                    muted=True,
                    volume=0.0,
                    loop=loop,
                    paused=self._external_paused,
                    is_intro=self.cli_once,
                    on_intro_finished=self._on_intro_finished if self.cli_once else None,
                )
            return

        state = load_state()
        video_enabled = bool(state.get("video_enabled", True))
        if not video_enabled:
            self._shutdown_all()
            self.quit()
            return

        bg = str(state.get("background", ""))
        intro = str(state.get("intro_path", ""))
        play_intros = bool(state.get("play_intros", True))
        muted = bool(state.get("muted", True))
        volume = float(state.get("volume", 0.0))
        scaling = str(state.get("scaling", "cover"))
        paused = bool(state.get("paused", False)) or self._external_paused

        use_intro = False
        target = ""
        if bg and Path(bg).suffix.lower() in VIDEO_EXTENSIONS and Path(bg).is_file():
            target = bg
            self._intro_done_for = ""
        elif intro and play_intros and Path(intro).is_file() and intro != self._intro_done_for:
            target = intro
            use_intro = True
        else:
            # Static wallpaper with no pending intro: quit cleanly
            self._shutdown_all()
            self.quit()
            return

        for win in self.windows_by_monitor:
            win.set_scaling(scaling)
            win.load_video(
                target,
                muted=muted,
                volume=volume,
                loop=not use_intro,
                paused=paused,
                is_intro=use_intro,
                on_intro_finished=lambda t=target: self._on_intro_finished(t),
            )

    def _on_intro_finished(self, intro_path: str = "") -> None:
        self._intro_done_for = intro_path
        self._shutdown_all()
        self.quit()

    def _shutdown_all(self) -> None:
        for win in self.windows_by_monitor:
            win.shutdown()
        self.windows_by_monitor = []


def main() -> int:
    cli_video = ""
    cli_once = "--once" in sys.argv
    args = [a for a in sys.argv[1:] if a != "--once"]
    if args:
        cli_video = str(Path(args[0]).expanduser().resolve())
    app = OmarchyVideoWallpaperApp(cli_video=cli_video, cli_once=cli_once)
    return app.run(None)


if __name__ == "__main__":
    raise SystemExit(main())
