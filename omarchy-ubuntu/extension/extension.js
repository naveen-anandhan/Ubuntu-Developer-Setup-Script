import Clutter from 'gi://Clutter';
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import GObject from 'gi://GObject';
import Meta from 'gi://Meta';
import St from 'gi://St';

import {Extension} from 'resource:///org/gnome/shell/extensions/extension.js';
import * as AltTab from 'resource:///org/gnome/shell/ui/altTab.js';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';
import * as PanelMenu from 'resource:///org/gnome/shell/ui/panelMenu.js';
import * as PopupMenu from 'resource:///org/gnome/shell/ui/popupMenu.js';
import {Workspace} from 'resource:///org/gnome/shell/ui/workspace.js';

const VIDEO_EXTS = ['.mp4', '.webm', '.mkv', '.mov', '.avi', '.m4v', '.gif'];
const IMAGE_EXTS = ['.png', '.jpg', '.jpeg', '.webp', '.bmp'];
const TITLE_PREFIX = 'OmarchyVideoWallpaper:';
const WM_CLASS_KEY = 'omarchy.videowallpaper';

function homePath(...parts) {
    return GLib.build_filenamev([GLib.get_home_dir(), ...parts]);
}

function readJsonFile(path) {
    try {
        const file = Gio.File.new_for_path(path);
        const [ok, bytes] = file.load_contents(null);
        if (!ok)
            return null;
        return JSON.parse(new TextDecoder().decode(bytes));
    } catch (_e) {
        return null;
    }
}

function writeJsonFile(path, data) {
    try {
        const file = Gio.File.new_for_path(path);
        const parent = file.get_parent();
        if (parent && !parent.query_exists(null))
            parent.make_directory_with_parents(null);
        const payload = new TextEncoder().encode(JSON.stringify(data, null, 2));
        file.replace_contents(payload, null, false, Gio.FileCreateFlags.REPLACE_DESTINATION, null);
    } catch (e) {
        logError(e, 'omarchy-wallpaper: failed to write state');
    }
}

function isVideoPath(path) {
    if (!path)
        return false;
    const lower = path.toLowerCase();
    return VIDEO_EXTS.some(ext => lower.endsWith(ext));
}

function isWallpaperMetaWindow(metaWindow) {
    if (!metaWindow)
        return false;
    try {
        const title = metaWindow.get_title() || '';
        if (title.startsWith(TITLE_PREFIX))
            return true;
        const wmClass = (metaWindow.get_wm_class() || '').toLowerCase();
        if (wmClass.includes(WM_CLASS_KEY))
            return true;
        const appId = (metaWindow.get_gtk_application_id?.() || '').toLowerCase();
        if (appId.includes(WM_CLASS_KEY))
            return true;
    } catch (_e) {
        // Window may already be unmanaging
    }
    return false;
}

function listThemeIds() {
    const dir = Gio.File.new_for_path(homePath('.config', 'omarchy', 'themes'));
    const themes = [];
    try {
        const enumerator = dir.enumerate_children(
            'standard::name,standard::type',
            Gio.FileQueryInfoFlags.NONE,
            null
        );
        let info;
        while ((info = enumerator.next_file(null)) !== null) {
            if (info.get_file_type() !== Gio.FileType.DIRECTORY)
                continue;
            const id = info.get_name();
            const manifest = readJsonFile(homePath('.config', 'omarchy', 'themes', id, 'theme.json'));
            themes.push({
                id,
                name: manifest?.name || id.replace(/-/g, ' '),
            });
        }
        enumerator.close(null);
    } catch (_e) {
        // Folder not created yet
    }
    themes.sort((a, b) => a.name.localeCompare(b.name));
    return themes;
}

function listBackgroundsForTheme(themeId) {
    const dir = Gio.File.new_for_path(homePath('.config', 'omarchy', 'backgrounds', themeId));
    const items = [];
    try {
        const enumerator = dir.enumerate_children(
            'standard::name,standard::type',
            Gio.FileQueryInfoFlags.NONE,
            null
        );
        let info;
        while ((info = enumerator.next_file(null)) !== null) {
            if (info.get_file_type() !== Gio.FileType.REGULAR)
                continue;
            const name = info.get_name();
            const lower = name.toLowerCase();
            const isVid = VIDEO_EXTS.some(ext => lower.endsWith(ext));
            const isImg = IMAGE_EXTS.some(ext => lower.endsWith(ext));
            if (!isVid && !isImg)
                continue;
            items.push({
                name,
                path: homePath('.config', 'omarchy', 'backgrounds', themeId, name),
                isVideo: isVid,
            });
        }
        enumerator.close(null);
    } catch (_e) {
        // Folder missing
    }
    items.sort((a, b) => {
        if (a.isVideo !== b.isVideo)
            return a.isVideo ? -1 : 1;
        return a.name.localeCompare(b.name);
    });
    return items;
}

function runDetached(argv) {
    try {
        Gio.Subprocess.new(argv, Gio.SubprocessFlags.NONE);
    } catch (e) {
        logError(e, `omarchy-wallpaper: failed to run ${argv.join(' ')}`);
    }
}

const OmarchyIndicator = GObject.registerClass(
class OmarchyIndicator extends PanelMenu.Button {
    _init(extension) {
        super._init(0.0, 'Omarchy Themes & Live Wallpaper', false);
        this._extension = extension;

        this._label = new St.Label({
            text: '◈',
            y_align: Clutter.ActorAlign.CENTER,
            style_class: 'omarchy-indicator-label',
        });
        this.add_child(this._label);

        this.menu.connect('open-state-changed', (_menu, isOpen) => {
            if (isOpen)
                this._rebuildMenu();
        });
        this._rebuildMenu();
    }

    _rebuildMenu() {
        this.menu.removeAll();
        const state = this._extension.readState();
        const videoEnabled = state.video_enabled !== false;
        const paused = Boolean(state.paused);
        const muted = state.muted !== false;
        const activeTheme = state.theme || 'tokyo-night';
        const activeBg = state.background || '';

        const header = new PopupMenu.PopupMenuItem(`Omarchy · ${activeTheme}`, {reactive: false});
        this.menu.addMenuItem(header);

        const videoSwitch = new PopupMenu.PopupSwitchMenuItem('Live Video Wallpaper', videoEnabled);
        videoSwitch.connect('toggled', (_item, active) => {
            this._extension.updateStateField('video_enabled', active);
        });
        this.menu.addMenuItem(videoSwitch);

        const pauseSwitch = new PopupMenu.PopupSwitchMenuItem('Playback Running', !paused);
        pauseSwitch.connect('toggled', (_item, active) => {
            this._extension.updateStateField('paused', !active);
        });
        this.menu.addMenuItem(pauseSwitch);

        const muteSwitch = new PopupMenu.PopupSwitchMenuItem('Mute Video Audio', muted);
        muteSwitch.connect('toggled', (_item, active) => {
            this._extension.updateStateField('muted', active);
        });
        this.menu.addMenuItem(muteSwitch);

        this.menu.addMenuItem(new PopupMenu.PopupSeparatorMenuItem());

        const nextBg = new PopupMenu.PopupMenuItem('Next Wallpaper');
        nextBg.connect('activate', () => {
            runDetached([homePath('.local', 'bin', 'omarchy-bg'), 'next']);
        });
        this.menu.addMenuItem(nextBg);

        const nextTheme = new PopupMenu.PopupMenuItem('Next Theme');
        nextTheme.connect('activate', () => {
            runDetached([homePath('.local', 'bin', 'omarchy-theme'), 'next']);
        });
        this.menu.addMenuItem(nextTheme);

        // Themes submenu
        const themesSub = new PopupMenu.PopupSubMenuMenuItem('Themes');
        for (const t of listThemeIds()) {
            const item = new PopupMenu.PopupMenuItem(t.name);
            item.setOrnament(
                t.id === activeTheme ? PopupMenu.Ornament.DOT : PopupMenu.Ornament.NONE
            );
            item.connect('activate', () => {
                runDetached([homePath('.local', 'bin', 'omarchy-theme'), 'set', t.id]);
            });
            themesSub.menu.addMenuItem(item);
        }
        this.menu.addMenuItem(themesSub);

        // Backgrounds submenu for active theme
        const bgsSub = new PopupMenu.PopupSubMenuMenuItem('Backgrounds');
        const bgs = listBackgroundsForTheme(activeTheme);
        if (bgs.length === 0) {
            bgsSub.menu.addMenuItem(new PopupMenu.PopupMenuItem('Drop videos in folder…', {reactive: false}));
        } else {
            for (const bg of bgs) {
                const tag = bg.isVideo ? '▶ ' : '';
                const item = new PopupMenu.PopupMenuItem(`${tag}${bg.name}`);
                item.setOrnament(
                    bg.path === activeBg ? PopupMenu.Ornament.DOT : PopupMenu.Ornament.NONE
                );
                item.connect('activate', () => {
                    runDetached([homePath('.local', 'bin', 'omarchy-bg'), 'set', bg.path]);
                });
                bgsSub.menu.addMenuItem(item);
            }
        }
        this.menu.addMenuItem(bgsSub);

        this.menu.addMenuItem(new PopupMenu.PopupSeparatorMenuItem());

        const openFolder = new PopupMenu.PopupMenuItem('Open Backgrounds Folder…');
        openFolder.connect('activate', () => {
            runDetached([homePath('.local', 'bin', 'omarchy-bg'), 'open']);
        });
        this.menu.addMenuItem(openFolder);

        const openSettings = new PopupMenu.PopupMenuItem('Omarchy Settings…');
        openSettings.connect('activate', () => {
            runDetached([homePath('.local', 'bin', 'omarchy-settings')]);
        });
        this.menu.addMenuItem(openSettings);

        this.syncVisual();
    }

    syncVisual() {
        const state = this._extension.readState();
        const dim = state.video_enabled === false || Boolean(state.paused);
        if (dim)
            this._label.add_style_class_name('omarchy-indicator-paused');
        else
            this._label.remove_style_class_name('omarchy-indicator-paused');
    }
});

export default class OmarchyWallpaperExtension extends Extension {
    enable() {
        this._settings = this.getSettings();
        this._indicator = null;
        this._signals = [];
        this._settingsSignals = [];
        this._clones = new Map(); // windowActor -> {clone, metaWindow, titleId, sizeId, destroyId}
        this._playerProc = null;
        this._stateMonitor = null;
        this._bgFolderMonitor = null;
        this._watchedTheme = '';
        this._stateDebounceId = 0;
        this._fullscreenTimerId = 0;
        this._restartTimerId = 0;
        this._locked = false;
        this._pausedByAuto = false;
        this._destroying = false;

        this._origIsOverviewWindow = null;
        this._origAltTabGetWindowList = null;

        this._patchShellWindowFilters();
        this._updateIndicator();
        this._connectSettings();

        if (Main.layoutManager._startingUp) {
            this._startupId = Main.layoutManager.connect('startup-complete', () => {
                Main.layoutManager.disconnect(this._startupId);
                this._startupId = 0;
                this._activate();
            });
        } else {
            this._activate();
        }
    }

    _patchShellWindowFilters() {
        try {
            if (typeof Workspace?.prototype?._isOverviewWindow === 'function') {
                this._origIsOverviewWindow = Workspace.prototype._isOverviewWindow;
                const orig = this._origIsOverviewWindow;
                Workspace.prototype._isOverviewWindow = function (win) {
                    const metaWin = win?.meta_window || win;
                    if (isWallpaperMetaWindow(metaWin))
                        return false;
                    return orig.call(this, win);
                };
            }
        } catch (_e) {
            // Safe fallback
        }

        try {
            if (typeof AltTab?.WindowSwitcherPopup?.prototype?._getWindowList === 'function') {
                this._origAltTabGetWindowList = AltTab.WindowSwitcherPopup.prototype._getWindowList;
                const orig = this._origAltTabGetWindowList;
                AltTab.WindowSwitcherPopup.prototype._getWindowList = function () {
                    const list = orig.call(this) || [];
                    return list.filter(w => !isWallpaperMetaWindow(w));
                };
            }
        } catch (_e) {
            // Safe fallback
        }
    }

    _restoreShellWindowFilters() {
        if (this._origIsOverviewWindow) {
            Workspace.prototype._isOverviewWindow = this._origIsOverviewWindow;
            this._origIsOverviewWindow = null;
        }
        if (this._origAltTabGetWindowList) {
            AltTab.WindowSwitcherPopup.prototype._getWindowList = this._origAltTabGetWindowList;
            this._origAltTabGetWindowList = null;
        }
    }

    _activate() {
        this._connectSignal(global.display, 'window-created', (_display, metaWindow) => {
            this._inspectWindow(metaWindow);
        });

        this._connectSignal(global.display, 'notify::focus-window', () => {
            const fw = global.display.get_focus_window();
            if (fw && isWallpaperMetaWindow(fw)) {
                try {
                    fw.lower();
                    global.display.focus_default_window(global.get_current_time());
                } catch (_e) {
                    // Ignore
                }
            }
        });

        this._connectSignal(Main.layoutManager, 'monitors-changed', () => {
            this._repositionAllClones();
        });

        if (Main.screenShield) {
            this._locked = Boolean(Main.screenShield.locked);
            this._connectSignal(Main.screenShield, 'locked-changed', () => {
                this._locked = Boolean(Main.screenShield.locked);
                this._syncAutoPause();
            });
        }

        // Capture any player windows already open
        for (const actor of global.get_window_actors()) {
            const mw = actor.get_meta_window();
            if (mw)
                this._inspectWindow(mw);
        }

        this._watchStateFile();
        this._syncState();

        // Lightweight check for fullscreen auto-pause (every 1.2s)
        this._fullscreenTimerId = GLib.timeout_add(GLib.PRIORITY_DEFAULT_IDLE, 1200, () => {
            this._syncAutoPause();
            return GLib.SOURCE_CONTINUE;
        });
    }

    _connectSignal(obj, signal, callback) {
        const id = obj.connect(signal, callback);
        this._signals.push({obj, id});
    }

    _connectSettings() {
        const indId = this._settings.connect('changed::show-indicator', () => {
            this._updateIndicator();
        });
        this._settingsSignals.push(indId);

        for (const key of ['video-enabled', 'paused', 'muted', 'pause-on-fullscreen']) {
            const id = this._settings.connect(`changed::${key}`, () => {
                if (this._indicator)
                    this._indicator.syncVisual();
                this._syncState();
            });
            this._settingsSignals.push(id);
        }
    }

    _updateIndicator() {
        const shouldShow = this._settings.get_boolean('show-indicator');
        if (shouldShow && !this._indicator) {
            this._indicator = new OmarchyIndicator(this);
            Main.panel.addToStatusArea(this.uuid, this._indicator);
        } else if (!shouldShow && this._indicator) {
            this._indicator.destroy();
            this._indicator = null;
        }
    }

    readState() {
        return readJsonFile(homePath('.config', 'omarchy', 'current', 'state.json')) || {
            theme: this._settings.get_string('active-theme') || 'tokyo-night',
            background: this._settings.get_string('active-background') || '',
            video_enabled: this._settings.get_boolean('video-enabled'),
            muted: this._settings.get_boolean('muted'),
            volume: this._settings.get_double('volume'),
            pause_on_fullscreen: this._settings.get_boolean('pause-on-fullscreen'),
            play_intros: this._settings.get_boolean('play-intros'),
            paused: this._settings.get_boolean('paused'),
            scaling: this._settings.get_string('video-scaling') || 'cover',
        };
    }

    updateStateField(key, value) {
        const state = this.readState();
        state[key] = value;
        state.timestamp = Date.now() / 1000.0;
        writeJsonFile(homePath('.config', 'omarchy', 'current', 'state.json'), state);
        if (key === 'video_enabled')
            this._settings.set_boolean('video-enabled', Boolean(value));
        else if (key === 'muted')
            this._settings.set_boolean('muted', Boolean(value));
        else if (key === 'paused')
            this._settings.set_boolean('paused', Boolean(value));
        this._syncState();
    }

    _watchStateFile() {
        const statePath = homePath('.config', 'omarchy', 'current', 'state.json');
        const stateFile = Gio.File.new_for_path(statePath);
        try {
            const parent = stateFile.get_parent();
            if (parent && !parent.query_exists(null))
                parent.make_directory_with_parents(null);
            this._stateMonitor = stateFile.monitor_file(Gio.FileMonitorFlags.NONE, null);
            this._stateMonitor.connect('changed', () => {
                if (this._stateDebounceId)
                    GLib.source_remove(this._stateDebounceId);
                this._stateDebounceId = GLib.timeout_add(GLib.PRIORITY_DEFAULT, 150, () => {
                    this._stateDebounceId = 0;
                    this._syncState();
                    return GLib.SOURCE_REMOVE;
                });
            });
        } catch (e) {
            logError(e, 'omarchy-wallpaper: state monitor failed');
        }
    }

    _watchBackgroundFolder(themeId) {
        if (themeId === this._watchedTheme && this._bgFolderMonitor)
            return;
        if (this._bgFolderMonitor) {
            this._bgFolderMonitor.cancel();
            this._bgFolderMonitor = null;
        }
        this._watchedTheme = themeId;
        const folder = Gio.File.new_for_path(homePath('.config', 'omarchy', 'backgrounds', themeId));
        try {
            if (!folder.query_exists(null))
                folder.make_directory_with_parents(null);
            this._bgFolderMonitor = folder.monitor_directory(Gio.FileMonitorFlags.NONE, null);
            this._bgFolderMonitor.connect('changed', (_mon, file, _other, eventType) => {
                if (eventType !== Gio.FileMonitorEvent.CREATED &&
                    eventType !== Gio.FileMonitorEvent.CHANGES_DONE_HINT &&
                    eventType !== Gio.FileMonitorEvent.MOVED_IN)
                    return;
                const name = file?.get_basename() || '';
                if (name && isVideoPath(name) && !name.startsWith('.')) {
                    try {
                        Main.notify(
                            'Omarchy Live Wallpaper',
                            `Added video "${name}" to ${themeId}. Select it from the Omarchy menu.`
                        );
                    } catch (_e) {
                        // Ignore notification error
                    }
                }
            });
        } catch (_e) {
            // Optional watcher
        }
    }

    _syncState() {
        if (this._destroying)
            return;
        const state = this.readState();
        this._watchBackgroundFolder(state.theme || 'tokyo-night');

        if (this._indicator)
            this._indicator.syncVisual();

        const bg = state.background || '';
        const intro = state.intro_path || '';
        const wantVideo =
            state.video_enabled !== false &&
            (isVideoPath(bg) || (Boolean(intro) && state.play_intros !== false));

        if (wantVideo)
            this._ensurePlayerRunning();
        else
            this._stopPlayer();

        this._syncAutoPause();
    }

    _syncAutoPause() {
        if (!this._playerProc)
            return;
        const state = this.readState();
        const pauseFullscreen = state.pause_on_fullscreen !== false;
        const hasFullscreen = pauseFullscreen && Main.layoutManager.monitors.some(m => m.inFullscreen);
        const shouldPause = this._locked || hasFullscreen || Boolean(state.paused);
        if (shouldPause === this._pausedByAuto)
            return;
        this._pausedByAuto = shouldPause;
        try {
            // SIGUSR1 = pause, SIGUSR2 = resume
            this._playerProc.send_signal(shouldPause ? 10 : 12);
        } catch (_e) {
            // Ignore if exiting
        }
    }

    _ensurePlayerRunning() {
        if (this._playerProc || this._destroying)
            return;
        const playerScript = homePath('.local', 'share', 'omarchy-ubuntu', 'omarchy-video-player.py');
        if (!Gio.File.new_for_path(playerScript).query_exists(null))
            return;
        try {
            const proc = Gio.Subprocess.new(
                ['python3', playerScript],
                Gio.SubprocessFlags.NONE
            );
            this._playerProc = proc;
            this._pausedByAuto = false;
            proc.wait_async(null, (_p, res) => {
                try {
                    proc.wait_finish(res);
                } catch (_e) {
                    // Ignored
                }
                if (this._playerProc === proc)
                    this._playerProc = null;
                this._pausedByAuto = false;
            });
        } catch (e) {
            logError(e, 'omarchy-wallpaper: failed to start video player');
        }
    }

    _stopPlayer() {
        if (this._playerProc) {
            try {
                this._playerProc.send_signal(15); // SIGTERM
            } catch (_e) {
                try {
                    this._playerProc.force_exit();
                } catch (_e2) {
                    // Ignored
                }
            }
            this._playerProc = null;
        }
        this._destroyAllClones();
    }

    _inspectWindow(metaWindow) {
        if (!metaWindow)
            return;
        if (isWallpaperMetaWindow(metaWindow)) {
            this._attachWallpaperWindow(metaWindow);
            return;
        }
        // On Wayland, title and app-id can arrive shortly after window-created
        let cleaned = false;
        let titleId = 0;
        let classId = 0;
        let timeoutId = 0;

        const cleanup = () => {
            if (cleaned)
                return;
            cleaned = true;
            if (timeoutId) {
                GLib.source_remove(timeoutId);
                timeoutId = 0;
            }
            if (titleId) {
                try {
                    metaWindow.disconnect(titleId);
                } catch (_e) {}
                titleId = 0;
            }
            if (classId) {
                try {
                    metaWindow.disconnect(classId);
                } catch (_e) {}
                classId = 0;
            }
        };

        titleId = metaWindow.connect('notify::title', () => {
            if (isWallpaperMetaWindow(metaWindow)) {
                cleanup();
                this._attachWallpaperWindow(metaWindow);
            }
        });
        classId = metaWindow.connect('notify::wm-class', () => {
            if (isWallpaperMetaWindow(metaWindow)) {
                cleanup();
                this._attachWallpaperWindow(metaWindow);
            }
        });
        timeoutId = GLib.timeout_add(GLib.PRIORITY_DEFAULT, 4000, () => {
            timeoutId = 0;
            cleanup();
            return GLib.SOURCE_REMOVE;
        });
    }

    _attachWallpaperWindow(metaWindow) {
        const actor = metaWindow.get_compositor_private();
        if (!actor || this._clones.has(actor))
            return;

        const title = metaWindow.get_title() || '';
        let monitorIndex = 0;
        if (title.startsWith(TITLE_PREFIX)) {
            const parsed = parseInt(title.slice(TITLE_PREFIX.length), 10);
            if (!Number.isNaN(parsed) && parsed >= 0)
                monitorIndex = parsed;
        }

        const monitor = Main.layoutManager.monitors[monitorIndex] || Main.layoutManager.primaryMonitor;
        if (!monitor)
            return;

        try {
            metaWindow.unmaximize();
        } catch (_e) {}

        try {
            metaWindow.stick();
            metaWindow.move_resize_frame(true, monitor.x, monitor.y, monitor.width, monitor.height);
            metaWindow.lower();
        } catch (_e) {
            // Safe fallback
        }

        actor.set_reactive(false);
        actor.set_opacity(255);
        try {
            const parent = actor.get_parent();
            if (parent === global.window_group) {
                // Keep actor right above _backgroundGroup (below desktop icons & all windows)
                // so Mutter continues sending Wayland frame callbacks without throttling.
                global.window_group.set_child_above_sibling(actor, Main.layoutManager._backgroundGroup);
            }
        } catch (_e) {
            try {
                actor.lower_bottom?.();
            } catch (_e2) {}
        }

        const clone = new Clutter.Clone({
            source: actor,
            reactive: false,
            x: monitor.x,
            y: monitor.y,
            width: monitor.width,
            height: monitor.height,
        });
        Main.layoutManager._backgroundGroup.add_child(clone);
        try {
            Main.layoutManager._backgroundGroup.set_child_above_sibling(clone, null);
        } catch (_e) {}

        console.log(`[omarchy-wallpaper] attached ${title} on monitor ${monitorIndex} (${monitor.width}x${monitor.height})`);

        const destroyId = actor.connect('destroy', () => {
            this._detachClone(actor);
        });
        const unmanageId = metaWindow.connect('unmanaged', () => {
            this._detachClone(actor);
        });
        const sizeId = metaWindow.connect('size-changed', () => {
            const mon = Main.layoutManager.monitors[monitorIndex] || Main.layoutManager.primaryMonitor;
            if (mon) {
                clone.set_position(mon.x, mon.y);
                clone.set_size(mon.width, mon.height);
            }
        });

        this._clones.set(actor, {clone, metaWindow, monitorIndex, destroyId, unmanageId, sizeId});
    }

    _repositionAllClones() {
        for (const entry of this._clones.values()) {
            const mon = Main.layoutManager.monitors[entry.monitorIndex] || Main.layoutManager.primaryMonitor;
            if (!mon)
                continue;
            try {
                entry.metaWindow.move_resize_frame(true, mon.x, mon.y, mon.width, mon.height);
                entry.clone.set_position(mon.x, mon.y);
                entry.clone.set_size(mon.width, mon.height);
            } catch (_e) {
                // Ignore transient state
            }
        }
    }

    _detachClone(actor) {
        const entry = this._clones.get(actor);
        if (!entry)
            return;
        this._clones.delete(actor);
        try {
            actor.disconnect(entry.destroyId);
        } catch (_e) {}
        try {
            entry.metaWindow.disconnect(entry.unmanageId);
        } catch (_e) {}
        try {
            entry.metaWindow.disconnect(entry.sizeId);
        } catch (_e) {}
        try {
            const p = entry.clone.get_parent();
            if (p)
                p.remove_child(entry.clone);
            entry.clone.destroy();
        } catch (_e) {}
    }

    _destroyAllClones() {
        for (const actor of [...this._clones.keys()])
            this._detachClone(actor);
    }

    disable() {
        this._destroying = true;

        if (this._startupId) {
            Main.layoutManager.disconnect(this._startupId);
            this._startupId = 0;
        }
        if (this._stateDebounceId) {
            GLib.source_remove(this._stateDebounceId);
            this._stateDebounceId = 0;
        }
        if (this._fullscreenTimerId) {
            GLib.source_remove(this._fullscreenTimerId);
            this._fullscreenTimerId = 0;
        }
        if (this._restartTimerId) {
            GLib.source_remove(this._restartTimerId);
            this._restartTimerId = 0;
        }
        if (this._stateMonitor) {
            this._stateMonitor.cancel();
            this._stateMonitor = null;
        }
        if (this._bgFolderMonitor) {
            this._bgFolderMonitor.cancel();
            this._bgFolderMonitor = null;
        }

        for (const {obj, id} of this._signals) {
            try {
                obj.disconnect(id);
            } catch (_e) {}
        }
        this._signals = [];

        if (this._settings) {
            for (const id of this._settingsSignals) {
                try {
                    this._settings.disconnect(id);
                } catch (_e) {}
            }
        }
        this._settingsSignals = [];

        this._stopPlayer();
        this._restoreShellWindowFilters();

        if (this._indicator) {
            this._indicator.destroy();
            this._indicator = null;
        }

        this._settings = null;
    }
}
