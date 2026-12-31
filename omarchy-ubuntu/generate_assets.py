#!/usr/bin/env python3
"""Generate crisp themed static wallpapers (1080p PNG) and seamless looping live wallpapers (720p H.264 MP4)."""

from __future__ import annotations

import math
import random
import sys
import time
from pathlib import Path

import cairo
import gi

gi.require_version("Gst", "1.0")
from gi.repository import Gst

from omarchy_core import BACKGROUNDS_DIR, THEMES_DIR, ensure_dirs, install_builtin_theme_files
from themes_data import BUILTIN_THEMES

Gst.init(None)


def hex_rgb(value: str) -> tuple[float, float, float]:
    s = value.lstrip("#")
    return (int(s[0:2], 16) / 255.0, int(s[2:4], 16) / 255.0, int(s[4:6], 16) / 255.0)


def mix_rgb(a: tuple[float, float, float], b: tuple[float, float, float], t: float) -> tuple[float, float, float]:
    return (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t, a[2] + (b[2] - a[2]) * t)


def draw_radial_glow(
    ctx: cairo.Context, cx: float, cy: float, radius: float, color: tuple[float, float, float], alpha: float
) -> None:
    grad = cairo.RadialGradient(cx, cy, 0, cx, cy, radius)
    grad.add_color_stop_rgba(0.0, color[0], color[1], color[2], alpha)
    grad.add_color_stop_rgba(0.45, color[0], color[1], color[2], alpha * 0.42)
    grad.add_color_stop_rgba(1.0, color[0], color[1], color[2], 0.0)
    ctx.set_source(grad)
    ctx.arc(cx, cy, radius, 0, math.tau)
    ctx.fill()


def draw_mountain_ridge(
    ctx: cairo.Context,
    w: int,
    h: int,
    base_y: float,
    amp: float,
    color: tuple[float, float, float],
    alpha: float,
    seed: int,
    freqs: tuple[float, float, float] = (1.5, 3.7, 7.3),
) -> None:
    ctx.new_path()
    ctx.move_to(0, h)
    steps = 120
    for i in range(steps + 1):
        nx = i / steps
        x = nx * w
        y = (
            base_y
            + math.sin(nx * math.tau * freqs[0] + seed * 1.1) * amp * 0.55
            + math.sin(nx * math.tau * freqs[1] + seed * 2.3) * amp * 0.30
            + math.cos(nx * math.tau * freqs[2] + seed * 0.7) * amp * 0.15
        )
        ctx.line_to(x, y)
    ctx.line_to(w, h)
    ctx.close_path()
    ctx.set_source_rgba(color[0], color[1], color[2], alpha)
    ctx.fill()


def make_base_surface(theme: dict, w: int, h: int) -> cairo.ImageSurface:
    surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, w, h)
    ctx = cairo.Context(surf)
    bg = hex_rgb(theme["bg"])
    surface = hex_rgb(theme["surface"])
    accent = hex_rgb(theme["accent"])
    accent2 = hex_rgb(theme["accent2"])
    accent3 = hex_rgb(theme["accent3"])
    warm = hex_rgb(theme["warm"])
    is_light = theme.get("scheme") == "light"
    style = theme.get("wallpaper_style", "aurora_peaks")

    # Sky / backdrop gradient
    grad = cairo.LinearGradient(0, 0, w * 0.35, h)
    if is_light:
        grad.add_color_stop_rgb(0.0, *mix_rgb(bg, accent2, 0.08))
        grad.add_color_stop_rgb(0.55, *bg)
        grad.add_color_stop_rgb(1.0, *mix_rgb(bg, surface, 0.55))
    else:
        grad.add_color_stop_rgb(0.0, *mix_rgb(bg, (0, 0, 0), 0.32))
        grad.add_color_stop_rgb(0.58, *bg)
        grad.add_color_stop_rgb(1.0, *mix_rgb(surface, accent, 0.12))
    ctx.set_source(grad)
    ctx.rectangle(0, 0, w, h)
    ctx.fill()

    # Subtle ambient glow orbs
    if style == "aurora_peaks":
        draw_radial_glow(ctx, w * 0.25, h * 0.28, w * 0.38, accent, 0.22)
        draw_radial_glow(ctx, w * 0.72, h * 0.22, w * 0.34, accent3, 0.20)
        draw_radial_glow(ctx, w * 0.52, h * 0.45, w * 0.28, accent2, 0.14)
    elif style == "nordic_aurora":
        draw_radial_glow(ctx, w * 0.50, h * 0.22, w * 0.46, accent, 0.20)
        draw_radial_glow(ctx, w * 0.28, h * 0.32, w * 0.30, accent2, 0.14)
    elif style == "sunset_dunes":
        draw_radial_glow(ctx, w * 0.56, h * 0.42, w * 0.38, accent2, 0.24)
        draw_radial_glow(ctx, w * 0.48, h * 0.34, w * 0.22, accent, 0.28)
        # Soft sun disc
        sun_g = cairo.LinearGradient(0, h * 0.25, 0, h * 0.56)
        sun_g.add_color_stop_rgba(0, *accent, 0.85)
        sun_g.add_color_stop_rgba(1, *accent2, 0.35)
        ctx.set_source(sun_g)
        ctx.arc(w * 0.50, h * 0.42, min(w, h) * 0.14, 0, math.tau)
        ctx.fill()
    elif style == "synthwave":
        draw_radial_glow(ctx, w * 0.50, h * 0.46, w * 0.44, accent, 0.32)
        draw_radial_glow(ctx, w * 0.50, h * 0.50, w * 0.25, accent3, 0.22)
        # Striped outrun sun
        ctx.save()
        cx, cy, r = w * 0.50, h * 0.44, min(w, h) * 0.19
        ctx.arc(cx, cy, r, 0, math.tau)
        ctx.clip()
        sg = cairo.LinearGradient(0, cy - r, 0, cy + r)
        sg.add_color_stop_rgb(0, *accent3)
        sg.add_color_stop_rgb(0.55, *warm)
        sg.add_color_stop_rgb(1, *accent)
        ctx.set_source(sg)
        ctx.rectangle(cx - r, cy - r, r * 2, r * 2)
        ctx.fill()
        ctx.set_source_rgba(*bg, 1.0)
        for i in range(6):
            sy = cy + r * (0.08 + i * 0.15)
            ctx.rectangle(cx - r, sy, r * 2, r * (0.02 + i * 0.011))
            ctx.fill()
        ctx.restore()
    elif style == "minimal_rings":
        draw_radial_glow(ctx, w * 0.5, h * 0.5, w * 0.42, accent, 0.10)
        ctx.set_line_width(max(1.2, w * 0.0012))
        for i in range(1, 9):
            ctx.set_source_rgba(*accent, 0.045 + (0.05 if i == 3 else 0.0))
            ctx.arc(w * 0.5, h * 0.5, min(w, h) * (0.09 * i), 0, math.tau)
            ctx.stroke()
    elif style == "nebula_drift":
        draw_radial_glow(ctx, w * 0.28, h * 0.35, w * 0.36, accent, 0.26)
        draw_radial_glow(ctx, w * 0.68, h * 0.55, w * 0.38, accent2, 0.22)
        draw_radial_glow(ctx, w * 0.52, h * 0.24, w * 0.28, accent3, 0.18)
    elif style == "cyber_grid":
        draw_radial_glow(ctx, w * 0.50, h * 0.48, w * 0.36, accent, 0.18)
        draw_radial_glow(ctx, w * 0.50, h * 0.15, w * 0.28, accent2, 0.10)
    elif style == "jade_rain":
        draw_radial_glow(ctx, w * 0.20, h * 0.22, w * 0.34, accent, 0.18)
        draw_radial_glow(ctx, w * 0.78, h * 0.40, w * 0.34, accent2, 0.16)
    elif style == "pastel_orbs":
        draw_radial_glow(ctx, w * 0.22, h * 0.30, w * 0.30, accent, 0.24)
        draw_radial_glow(ctx, w * 0.76, h * 0.32, w * 0.32, accent2, 0.22)
        draw_radial_glow(ctx, w * 0.48, h * 0.68, w * 0.34, accent3, 0.18)
    else:
        draw_radial_glow(ctx, w * 0.30, h * 0.32, w * 0.35, accent, 0.20 if not is_light else 0.14)
        draw_radial_glow(ctx, w * 0.74, h * 0.52, w * 0.33, accent2, 0.16 if not is_light else 0.12)

    # Subtle starfield for dark atmospheric themes
    if not is_light and style not in ("minimal_rings",):
        rng = random.Random(theme["id"])
        for _ in range(110):
            sx = rng.random() * w
            sy = rng.random() * h * 0.66
            sr = rng.uniform(0.6, 2.0) * (w / 1920.0)
            sa = rng.uniform(0.12, 0.55)
            ctx.set_source_rgba(*hex_rgb(theme["fg"]), sa)
            ctx.arc(sx, sy, max(0.5, sr), 0, math.tau)
            ctx.fill()

    return surf


def paint_static_overlay(ctx: cairo.Context, theme: dict, w: int, h: int, phase: float = 0.0) -> None:
    """Paint the themed landscape/abstract composition at time phase in [0, 2*pi)."""
    bg = hex_rgb(theme["bg"])
    surface = hex_rgb(theme["surface"])
    accent = hex_rgb(theme["accent"])
    accent2 = hex_rgb(theme["accent2"])
    accent3 = hex_rgb(theme["accent3"])
    is_light = theme.get("scheme") == "light"
    style = theme.get("wallpaper_style", "aurora_peaks")

    if style in ("aurora_peaks", "nordic_aurora"):
        # Flowing aurora curtains
        for idx, col in enumerate((accent, accent2, accent3)):
            ctx.new_path()
            base = h * (0.24 + idx * 0.065)
            ctx.move_to(0, base)
            for i in range(65):
                nx = i / 64.0
                x = nx * w
                y = (
                    base
                    + math.sin(nx * math.tau * 1.4 + phase + idx * 1.7) * h * 0.07
                    + math.cos(nx * math.tau * 2.5 - phase + idx) * h * 0.025
                )
                ctx.line_to(x, y)
            for i in range(64, -1, -1):
                nx = i / 64.0
                x = nx * w
                y = (
                    base
                    + h * (0.14 + 0.03 * math.sin(phase + nx * math.tau + idx))
                    + math.sin(nx * math.tau * 1.4 + phase + idx * 1.7) * h * 0.065
                )
                ctx.line_to(x, y)
            ctx.close_path()
            ag = cairo.LinearGradient(0, base - h * 0.06, 0, base + h * 0.18)
            ag.add_color_stop_rgba(0, *col, 0.0)
            ag.add_color_stop_rgba(0.45, *col, 0.24 if idx != 1 else 0.19)
            ag.add_color_stop_rgba(1, *col, 0.0)
            ctx.set_source(ag)
            ctx.fill()

        draw_mountain_ridge(ctx, w, h, h * 0.70, h * 0.11, mix_rgb(surface, bg, 0.35), 0.92, 1, (1.2, 2.8, 5.1))
        draw_mountain_ridge(ctx, w, h, h * 0.78, h * 0.09, mix_rgb(surface, (0, 0, 0), 0.25), 0.97, 4, (1.7, 3.4, 6.2))
        draw_mountain_ridge(ctx, w, h, h * 0.87, h * 0.06, mix_rgb(bg, (0, 0, 0), 0.45), 1.0, 9, (2.1, 4.1, 7.0))

    elif style in ("sunset_dunes", "forest_layers"):
        c1 = mix_rgb(bg, accent3 if not is_light else accent, 0.22 if not is_light else 0.18)
        c2 = mix_rgb(bg, accent2 if not is_light else accent3, 0.32 if not is_light else 0.24)
        c3 = mix_rgb(surface, (0, 0, 0), 0.30) if not is_light else mix_rgb(bg, accent, 0.34)
        c4 = mix_rgb(bg, (0, 0, 0), 0.48) if not is_light else mix_rgb(bg, accent2, 0.22)
        draw_mountain_ridge(ctx, w, h, h * 0.60, h * 0.065, c1, 0.88, 2, (1.0, 2.1, 4.2))
        draw_mountain_ridge(ctx, w, h, h * 0.70, h * 0.075, c2, 0.92, 5, (1.3, 2.5, 4.8))
        draw_mountain_ridge(ctx, w, h, h * 0.80, h * 0.060, c3, 0.96, 8, (1.8, 3.1, 5.6))
        draw_mountain_ridge(ctx, w, h, h * 0.89, h * 0.045, c4, 1.0, 12, (2.0, 3.9, 6.1))

    elif style in ("ocean_waves", "silk_waves"):
        for idx in range(5):
            t = idx / 4.0
            col = mix_rgb(accent if idx % 2 == 0 else accent2, bg, 0.55 - t * 0.20 if not is_light else 0.72 - t * 0.18)
            base_y = h * (0.48 + idx * 0.105)
            ctx.new_path()
            ctx.move_to(0, h)
            for i in range(96):
                nx = i / 95.0
                y = (
                    base_y
                    + math.sin(nx * math.tau * (1.2 + idx * 0.25) + phase + idx * 0.9) * h * 0.045
                    + math.cos(nx * math.tau * 2.1 - phase + idx) * h * 0.018
                )
                ctx.line_to(nx * w, y)
            ctx.line_to(w, h)
            ctx.close_path()
            ctx.set_source_rgba(*col, 0.78 if is_light else 0.68)
            ctx.fill()
            # Crest highlight line
            ctx.new_path()
            for i in range(96):
                nx = i / 95.0
                y = (
                    base_y
                    + math.sin(nx * math.tau * (1.2 + idx * 0.25) + phase + idx * 0.9) * h * 0.045
                    + math.cos(nx * math.tau * 2.1 - phase + idx) * h * 0.018
                )
                if i == 0:
                    ctx.move_to(nx * w, y)
                else:
                    ctx.line_to(nx * w, y)
            ctx.set_source_rgba(*(accent3 if idx == 1 else accent2), 0.28 if is_light else 0.24)
            ctx.set_line_width(max(1.5, w * 0.0016))
            ctx.stroke()

    elif style in ("synthwave", "cyber_grid"):
        horizon = h * 0.56
        grid_col = accent2 if style == "synthwave" else accent
        # Solid ground under horizon
        gg = cairo.LinearGradient(0, horizon, 0, h)
        gg.add_color_stop_rgba(0, *mix_rgb(bg, grid_col, 0.14), 0.94)
        gg.add_color_stop_rgba(1, *mix_rgb(bg, (0, 0, 0), 0.55), 1.0)
        ctx.set_source(gg)
        ctx.rectangle(0, horizon, w, h - horizon)
        ctx.fill()

        # Perspective vertical lines
        ctx.set_line_width(max(1.0, w * 0.0012))
        ctx.set_source_rgba(*grid_col, 0.42)
        for i in range(-12, 13):
            bx = w * 0.5 + i * w * 0.12
            tx = w * 0.5 + i * w * 0.012
            ctx.move_to(tx, horizon)
            ctx.line_to(bx, h)
            ctx.stroke()

        # Moving horizontal perspective lines (seamless loop over phase)
        offset = (phase / math.tau) % 1.0
        for i in range(14):
            p = (i + offset) / 14.0
            y = horizon + (p * p) * (h - horizon)
            ctx.set_source_rgba(*(accent if style == "synthwave" else grid_col), 0.18 + p * 0.50)
            ctx.move_to(0, y)
            ctx.line_to(w, y)
            ctx.stroke()

        # Horizon glow line
        ctx.set_line_width(max(2.0, w * 0.002))
        ctx.set_source_rgba(*grid_col, 0.85)
        ctx.move_to(0, horizon)
        ctx.line_to(w, horizon)
        ctx.stroke()

    elif style == "minimal_rings":
        ctx.set_line_width(max(2.0, w * 0.0018))
        ctx.set_source_rgba(*accent, 0.55)
        ctx.arc(w * 0.5, h * 0.5, min(w, h) * 0.22, -0.6, 2.2)
        ctx.stroke()
        draw_mountain_ridge(ctx, w, h, h * 0.84, h * 0.04, mix_rgb(surface, bg, 0.4), 0.90, 3)

    else:
        draw_mountain_ridge(ctx, w, h, h * 0.78, h * 0.08, mix_rgb(surface, bg, 0.25), 0.90, 7)
        draw_mountain_ridge(ctx, w, h, h * 0.88, h * 0.05, mix_rgb(bg, (0, 0, 0), 0.4), 0.98, 11)


def render_static_wallpaper(theme: dict, out_path: Path, w: int = 1920, h: int = 1080) -> None:
    surf = make_base_surface(theme, w, h)
    ctx = cairo.Context(surf)
    paint_static_overlay(ctx, theme, w, h, phase=0.4)
    if theme.get("live_style") == "osaka_rain":
        _draw_rain(ctx, theme, w, h, 0.0, count=90, seed=7)
    elif theme.get("live_style") == "catppuccin_orbs":
        _draw_orbs(ctx, theme, w, h, 0.0, count=14, seed=3)
    elif theme.get("live_style") == "gruvbox_embers":
        _draw_embers(ctx, theme, w, h, 0.0, count=48, seed=5)
    elif theme.get("live_style") == "ethereal_nebula":
        _draw_orbs(ctx, theme, w, h, 0.0, count=10, seed=13)
    elif theme.get("live_style") == "hackerman_rain":
        _draw_rain(ctx, theme, w, h, 0.0, count=72, seed=19)
    surf.write_to_png(str(out_path))


def _draw_orbs(ctx: cairo.Context, theme: dict, w: int, h: int, phase: float, count: int, seed: int) -> None:
    rng = random.Random(seed)
    colors = [hex_rgb(theme["accent"]), hex_rgb(theme["accent2"]), hex_rgb(theme["accent3"]), hex_rgb(theme["warm"])]
    for i in range(count):
        bx = rng.uniform(0.06, 0.94) * w
        by = rng.uniform(0.08, 0.88) * h
        rx = rng.uniform(0.025, 0.085) * w
        ry = rng.uniform(0.03, 0.09) * h
        radius = rng.uniform(0.04, 0.14) * min(w, h)
        col = colors[i % len(colors)]
        cx = bx + math.sin(phase + i * 0.9) * rx
        cy = by + math.cos(phase + i * 1.1) * ry
        alpha = 0.14 + 0.07 * math.sin(phase * 2 + i)
        draw_radial_glow(ctx, cx, cy, radius, col, alpha)
        ctx.set_source_rgba(*col, 0.22 + 0.08 * math.sin(phase + i))
        ctx.arc(cx, cy, radius * 0.16, 0, math.tau)
        ctx.fill()


def _draw_rain(ctx: cairo.Context, theme: dict, w: int, h: int, phase: float, count: int, seed: int) -> None:
    rng = random.Random(seed)
    colors = [hex_rgb(theme["accent"]), hex_rgb(theme["accent2"]), hex_rgb(theme["accent3"])]
    t = phase / math.tau
    ctx.set_line_cap(cairo.LINE_CAP_ROUND)
    for i in range(count):
        x = rng.uniform(0.02, 0.98) * w
        speed = rng.choice((1, 1, 2, 2, 3))
        start = rng.random()
        length = rng.uniform(0.07, 0.20) * h
        head_y = ((start + t * speed) % 1.28 - 0.14) * h
        col = colors[i % len(colors)]
        alpha = rng.uniform(0.18, 0.62)
        grad = cairo.LinearGradient(x, head_y - length, x, head_y)
        grad.add_color_stop_rgba(0.0, *col, 0.0)
        grad.add_color_stop_rgba(0.85, *col, alpha)
        grad.add_color_stop_rgba(1.0, *hex_rgb(theme["fg"]), min(0.95, alpha + 0.25))
        ctx.set_source(grad)
        ctx.set_line_width(rng.uniform(1.2, 3.0) * (w / 1280.0))
        ctx.move_to(x, head_y - length)
        ctx.line_to(x, head_y)
        ctx.stroke()


def _draw_embers(ctx: cairo.Context, theme: dict, w: int, h: int, phase: float, count: int, seed: int) -> None:
    rng = random.Random(seed)
    colors = [hex_rgb(theme["accent"]), hex_rgb(theme["accent2"]), hex_rgb(theme["warm"])]
    t = phase / math.tau
    for i in range(count):
        base_x = rng.uniform(0.04, 0.96) * w
        start_y = rng.random()
        speed = rng.choice((1, 1, 2))
        y = h * (1.06 - ((start_y + t * speed) % 1.12))
        x = base_x + math.sin(phase * 2 + i * 1.3) * (w * 0.018)
        r = rng.uniform(2.0, 5.5) * (w / 1280.0)
        col = colors[i % len(colors)]
        fade = max(0.0, min(1.0, y / (h * 0.85)))
        draw_radial_glow(ctx, x, y, r * 4.5, col, 0.30 * fade)
        ctx.set_source_rgba(*col, 0.80 * fade)
        ctx.arc(x, y, r, 0, math.tau)
        ctx.fill()


def _draw_bokeh(ctx: cairo.Context, theme: dict, w: int, h: int, phase: float, count: int, seed: int) -> None:
    rng = random.Random(seed)
    colors = [hex_rgb(theme["accent"]), hex_rgb(theme["accent2"]), hex_rgb(theme["accent3"])]
    for i in range(count):
        bx = rng.uniform(0.05, 0.95) * w
        by = rng.uniform(0.10, 0.72) * h
        cx = bx + math.sin(phase + i * 0.8) * w * 0.025
        cy = by + math.cos(phase + i * 1.2) * h * 0.03
        r = rng.uniform(8.0, 32.0) * (w / 1280.0)
        col = colors[i % len(colors)]
        a = 0.08 + 0.07 * math.sin(phase * 2 + i)
        draw_radial_glow(ctx, cx, cy, r * 2.2, col, a)


def render_live_video(theme: dict, out_path: Path, w: int = 1280, h: int = 720, fps: int = 24, seconds: int = 6) -> None:
    live = theme.get("live_style")
    if not live:
        return

    base = make_base_surface(theme, w, h)
    frame_surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, w, h)
    ctx = cairo.Context(frame_surf)
    total_frames = fps * seconds
    duration_ns = int(Gst.SECOND // fps)

    pipe_desc = (
        f"appsrc name=src format=time is-live=false do-timestamp=false "
        f"caps=video/x-raw,format=BGRx,width={w},height={h},framerate={fps}/1 ! "
        f"videoconvert ! "
        f"video/x-raw,format=I420 ! "
        f"x264enc tune=zerolatency speed-preset=ultrafast bitrate=2200 key-int-max={fps * 2} ! "
        f"mp4mux faststart=true ! "
        f"filesink location={out_path}"
    )
    pipeline = Gst.parse_launch(pipe_desc)
    appsrc = pipeline.get_by_name("src")
    bus = pipeline.get_bus()
    pipeline.set_state(Gst.State.PLAYING)

    try:
        for i in range(total_frames):
            phase = (i / total_frames) * math.tau
            ctx.set_source_surface(base, 0, 0)
            ctx.paint()

            paint_static_overlay(ctx, theme, w, h, phase=phase)
            if live == "tokyo_aurora":
                _draw_bokeh(ctx, theme, w, h, phase, count=20, seed=11)
            elif live == "catppuccin_orbs":
                _draw_orbs(ctx, theme, w, h, phase, count=14, seed=3)
            elif live == "gruvbox_embers":
                _draw_embers(ctx, theme, w, h, phase, count=48, seed=5)
            elif live == "nord_aurora":
                _draw_bokeh(ctx, theme, w, h, phase, count=14, seed=2)
            elif live == "rose_ribbons":
                _draw_bokeh(ctx, theme, w, h, phase, count=24, seed=8)
            elif live == "kanagawa_waves":
                _draw_bokeh(ctx, theme, w, h, phase, count=10, seed=17)
            elif live == "osaka_rain":
                _draw_rain(ctx, theme, w, h, phase, count=95, seed=7)
            elif live == "ethereal_nebula":
                _draw_orbs(ctx, theme, w, h, phase, count=11, seed=13)
                _draw_bokeh(ctx, theme, w, h, phase, count=22, seed=21)
            elif live == "hackerman_rain":
                _draw_rain(ctx, theme, w, h, phase, count=80, seed=19)
            elif live == "retro_synthwave":
                _draw_embers(ctx, theme, w, h, phase, count=22, seed=29)

            frame_surf.flush()
            data = bytes(frame_surf.get_data())
            buf = Gst.Buffer.new_wrapped(data)
            buf.pts = i * duration_ns
            buf.duration = duration_ns
            ret = appsrc.emit("push-buffer", buf)
            if ret != Gst.FlowReturn.OK:
                raise RuntimeError(f"push-buffer failed for {theme['id']}: {ret}")

        appsrc.emit("end-of-stream")
        msg = bus.timed_pop_filtered(30 * Gst.SECOND, Gst.MessageType.EOS | Gst.MessageType.ERROR)
        if msg is None or msg.type == Gst.MessageType.ERROR:
            err = msg.parse_error()[0].message if msg else "timeout"
            raise RuntimeError(f"GStreamer encode failed for {theme['id']}: {err}")
    finally:
        pipeline.set_state(Gst.State.NULL)


def main() -> int:
    force = "--force" in sys.argv
    out_root = None
    if "--out-dir" in sys.argv:
        idx = sys.argv.index("--out-dir")
        if idx + 1 < len(sys.argv):
            out_root = Path(sys.argv[idx + 1]).expanduser().resolve()

    if out_root is None:
        ensure_dirs()
        install_builtin_theme_files()
        themes_root = THEMES_DIR
        bgs_root = BACKGROUNDS_DIR
    else:
        themes_root = out_root / "themes"
        bgs_root = out_root / "backgrounds"
        themes_root.mkdir(parents=True, exist_ok=True)
        bgs_root.mkdir(parents=True, exist_ok=True)

    t0 = time.time()
    static_count = 0
    live_count = 0

    for theme in BUILTIN_THEMES:
        tid = theme["id"]
        t_dir = themes_root / tid
        bg_dir = bgs_root / tid
        t_dir.mkdir(parents=True, exist_ok=True)
        bg_dir.mkdir(parents=True, exist_ok=True)
        (bg_dir / "intros").mkdir(exist_ok=True)
        (bg_dir / "loops").mkdir(exist_ok=True)
        static_path = bg_dir / f"omarchy-{tid}.png"
        preview_path = t_dir / "preview.png"

        if force or not (t_dir / "theme.json").exists():
            import json
            (t_dir / "theme.json").write_text(json.dumps(theme, indent=2), encoding="utf-8")

        if force or not static_path.exists():
            render_static_wallpaper(theme, static_path, w=1920, h=1080)
            static_count += 1
            print(f"[still] {tid} -> {static_path.name}", flush=True)

        if force or not preview_path.exists():
            render_static_wallpaper(theme, preview_path, w=480, h=270)

        if theme.get("live_style"):
            live_path = bg_dir / f"omarchy-{tid}-live.mp4"
            if force or not live_path.exists() or live_path.stat().st_size < 10_000:
                if live_path.exists():
                    live_path.unlink()
                render_live_video(theme, live_path, w=1280, h=720, fps=24, seconds=6)
                live_count += 1
                size_kb = live_path.stat().st_size // 1024
                print(f"[live ] {tid} -> {live_path.name} ({size_kb} KB)", flush=True)

    print(f"Done in {time.time() - t0:.1f}s ({static_count} stills, {live_count} live videos)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
