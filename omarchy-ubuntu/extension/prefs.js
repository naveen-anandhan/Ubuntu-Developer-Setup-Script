import Adw from 'gi://Adw';
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import Gtk from 'gi://Gtk';

import {ExtensionPreferences} from 'resource:///org/gnome/Shell/Extensions/js/extensions/prefs.js';

export default class OmarchyWallpaperPreferences extends ExtensionPreferences {
    fillPreferencesWindow(window) {
        const settings = this.getSettings();
        window.set_default_size(520, 480);

        const page = new Adw.PreferencesPage({
            title: 'Omarchy',
            icon_name: 'preferences-desktop-wallpaper-symbolic',
        });

        const launchGroup = new Adw.PreferencesGroup({
            title: 'Omarchy Themes Studio',
            description: 'Open the full visual theme picker, live wallpaper gallery, and drag-and-drop video importer.',
        });

        const openRow = new Adw.ActionRow({
            title: 'Open Omarchy Settings',
            subtitle: 'Browse 16 built-in themes and live video wallpapers',
        });
        const openBtn = new Gtk.Button({
            label: 'Launch App',
            valign: Gtk.Align.CENTER,
            css_classes: ['suggested-action'],
        });
        openBtn.connect('clicked', () => {
            try {
                const bin = GLib.build_filenamev([GLib.get_home_dir(), '.local', 'bin', 'omarchy-settings']);
                Gio.Subprocess.new([bin], Gio.SubprocessFlags.NONE);
            } catch (_e) {
                Gio.Subprocess.new(['omarchy-settings'], Gio.SubprocessFlags.NONE);
            }
        });
        openRow.add_suffix(openBtn);
        launchGroup.add(openRow);
        page.add(launchGroup);

        const videoGroup = new Adw.PreferencesGroup({
            title: 'Live Video Wallpaper',
        });

        const addSwitch = (key, title, subtitle) => {
            const row = new Adw.SwitchRow({title, subtitle});
            settings.bind(key, row, 'active', Gio.SettingsBindFlags.DEFAULT);
            videoGroup.add(row);
        };

        addSwitch('video-enabled', 'Enable Video Wallpapers', 'Play .mp4/.webm/.mkv/.mov/.gif behind desktop icons');
        addSwitch('muted', 'Mute Audio', 'Keep live wallpapers silent');
        addSwitch('pause-on-fullscreen', 'Pause on Fullscreen', 'Save CPU/battery while gaming or watching videos');
        addSwitch('play-intros', 'Play Intro Animations', 'Play matching clips from intros/ when switching themes');
        addSwitch('show-indicator', 'Top-Bar Quick Menu', 'Show the Omarchy theme switcher icon in the top panel');

        page.add(videoGroup);
        window.add(page);
    }
}
