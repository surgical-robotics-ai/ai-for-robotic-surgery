#!/usr/bin/env python
"""Explore one recording: left and right video, and the x, y, z position of PSM1 and PSM2.

Requires: numpy, matplotlib, opencv-python-headless
    pip install numpy matplotlib opencv-python-headless

Usage:
    python view_recording.py path/to/dvrk-004-001              # recording folder
    python view_recording.py path/to/dvrk-004-001/dvrk-004-001_sync.json
    python view_recording.py path/to/dvrk-004-001 --frame 1500 --save snapshot.png   # no window

Controls:
    space          play / pause
    left / right   previous / next frame       (shift: 10 frames)
    up / down      faster / slower playback
    home / end     first / last frame
    click a plot   jump to that time
"""

import argparse
import csv
import json
import sys
import time
from pathlib import Path

import cv2
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.widgets import Button, Slider

ARMS = ("PSM1", "PSM2")
AXES = ("x", "y", "z")
COLORS = ("tab:red", "tab:green", "tab:blue")


class Video:
    """Frame access by index. Reads sequentially when moving forward a little, seeks otherwise."""

    def __init__(self, path):
        self.cap = cv2.VideoCapture(str(path))
        if not self.cap.isOpened():
            sys.exit(f"cannot open video {path}")
        self.n_frames = int(self.cap.get(cv2.CAP_PROP_FRAME_COUNT))
        self.pos = -1  # index of the last frame returned
        self.image = None

    def get(self, i):
        if i == self.pos:
            return self.image
        step = i - self.pos
        if 0 < step <= 30:
            for _ in range(step - 1):
                self.cap.grab()
        else:
            self.cap.set(cv2.CAP_PROP_POS_FRAMES, i)
        ok, bgr = self.cap.read()
        if not ok:
            return self.image
        self.pos, self.image = i, cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
        return self.image


def load_recording(path):
    """Read <name>_sync.json (one entry per frame) and open <name>_left.mp4 / <name>_right.mp4.

    The peg count is read from recordings.csv if it is in the recording's folder or its parent."""
    path = Path(path)
    if path.is_file():
        path = path.parent
    found = sorted(path.glob("*_sync.json"))
    if not found:
        sys.exit(f"no *_sync.json in {path}")
    name = found[0].name[:-len("_sync.json")]
    frames = json.loads(found[0].read_text())
    ts = np.array([f["ts_ns"] for f in frames], dtype=np.int64)
    t = (ts - ts[0]) / 1e9  # seconds since the first frame
    pos = {}
    for arm in ARMS:
        xyz = np.full((len(frames), 3), np.nan)
        for i, f in enumerate(frames):
            cp = f["topics"].get(f"/{arm}/measured_cp")
            if cp is not None:
                xyz[i] = cp["position"]
        pos[arm] = xyz * 1000.0  # m -> mm
    videos = {side: Video(path / f"{name}_{side}.mp4") for side in ("left", "right")}
    for side, v in videos.items():
        if v.n_frames != len(frames):
            print(f"warning: {side} video has {v.n_frames} frames, JSON has {len(frames)}", file=sys.stderr)
    info = {"recording": name, "platform": name.split("-")[0], "pegs": None}
    for csv_path in (path / "recordings.csv", path.parent / "recordings.csv"):
        if csv_path.exists():
            with open(csv_path) as f:
                row = next((r for r in csv.DictReader(f) if r["name"] == name), None)
            if row and row.get("pegs"):
                info["pegs"] = row["pegs"]
            break
    return info, t, pos, videos


class Viewer:
    def __init__(self, sync, t, pos, videos):
        self.sync, self.t, self.pos, self.videos = sync, t, pos, videos
        self.n = len(t)
        self.i = 0
        self.playing = False
        self.speed = 1.0
        fps = (len(t) - 1) / (t[-1] - t[0]) if len(t) > 1 else 30
        self.timer_ms = int(max(1000 / min(fps, 30), 33))

        self.fig = plt.figure(figsize=(13, 9))
        gs = self.fig.add_gridspec(5, 2, height_ratios=[3.2, 1, 1, 1, 0.25], hspace=0.35, wspace=0.18,
                                   left=0.06, right=0.98, top=0.93, bottom=0.04)
        self.ims = {}
        for col, side in enumerate(("left", "right")):
            ax = self.fig.add_subplot(gs[0, col])
            self.ims[side] = ax.imshow(videos[side].get(0))
            ax.set_title(f"{side} camera", fontsize=10)
            ax.axis("off")

        self.cursors, self.dots, self.plot_axes = [], [], []
        for col, arm in enumerate(ARMS):
            frame_id = {"dvrk": "ECM", "ambf": f"{arm.lower()}/baselink"}.get(sync["platform"], "")
            for row, (axis, color) in enumerate(zip(AXES, COLORS)):
                ax = self.fig.add_subplot(gs[1 + row, col], sharex=self.plot_axes[0] if self.plot_axes else None)
                ax.plot(t, pos[arm][:, row], color=color, lw=1)
                ax.set_ylabel(f"{axis} [mm]", fontsize=9)
                ax.tick_params(labelsize=8)
                ax.grid(alpha=0.3)
                if row == 0:
                    ax.set_title(f"{arm} measured_cp position" + (f" (frame: {frame_id})" if frame_id else ""),
                                 fontsize=10)
                if row < 2:
                    ax.tick_params(labelbottom=False)
                else:
                    ax.set_xlabel("time [s]", fontsize=9)
                self.cursors.append(ax.axvline(0, color="k", lw=1))
                (dot,) = ax.plot([], [], "o", color=color, ms=4)
                self.dots.append((dot, arm, row))
                self.plot_axes.append(ax)
        self.plot_axes[0].set_xlim(t[0], t[-1])

        ax_play = self.fig.add_subplot(gs[4, 0])
        ax_play.set_position([0.06, 0.012, 0.07, 0.03])
        self.btn = Button(ax_play, "Play")
        self.btn.on_clicked(lambda _: self.toggle())
        ax_slider = self.fig.add_axes([0.20, 0.015, 0.70, 0.025])
        self.slider = Slider(ax_slider, "frame", 0, self.n - 1, valinit=0, valstep=1, valfmt="%d")
        self.slider.drawon = False  # we redraw it ourselves (blitting)
        self.slider.on_changed(lambda v: self.show(int(v), from_slider=True))
        self.title = self.fig.text(0.5, 0.965, "", ha="center", va="center", fontsize=11)

        # Blitting: everything static is cached as a background image; only the artists that change
        # each frame (videos, cursors, title, slider) are redrawn. ~6x faster than a full redraw.
        self.animated = (list(self.ims.values()) + self.cursors + [d for d, _, _ in self.dots] + [self.title]
                         + [a for a in (getattr(self.slider, n, None) for n in ("poly", "_handle", "valtext")) if a])
        for a in self.animated:
            a.set_animated(True)
        self.bg = None
        self.fig.canvas.mpl_connect("draw_event", self.on_draw)

        self.fig.canvas.mpl_connect("key_press_event", self.on_key)
        self.fig.canvas.mpl_connect("button_press_event", self.on_click)
        self.timer = self.fig.canvas.new_timer(interval=self.timer_ms)
        self.timer.add_callback(self.on_timer)
        self.show(0)

    # ---- drawing ----
    def show(self, i, from_slider=False):
        i = int(np.clip(i, 0, self.n - 1))
        self.i = i
        for side in ("left", "right"):
            self.ims[side].set_data(self.videos[side].get(i))
        for line in self.cursors:
            line.set_xdata([self.t[i], self.t[i]])
        for dot, arm, row in self.dots:
            dot.set_data([self.t[i]], [self.pos[arm][i, row]])
        s = self.sync
        pegs = s.get("pegs")
        self.title.set_text(
            f"{s['recording']}   ({s['platform']}, pegs: {pegs if pegs is not None else '?'})      "
            f"frame {i}/{self.n - 1}   t = {self.t[i]:.2f} s" + (f"   speed x{self.speed:g}" if self.playing else ""))
        if not from_slider and int(self.slider.val) != i:
            self.slider.eventson = False
            self.slider.set_val(i)
            self.slider.eventson = True
        self.refresh()

    def on_draw(self, event):
        """After every full redraw (start, resize, button press): cache the static background."""
        self.bg = self.fig.canvas.copy_from_bbox(self.fig.bbox)
        for a in self.animated:
            self.fig.draw_artist(a)

    def refresh(self):
        c = self.fig.canvas
        if self.bg is None or not getattr(c, "supports_blit", False):
            c.draw_idle()
            return
        c.restore_region(self.bg)
        for a in self.animated:
            self.fig.draw_artist(a)
        c.blit(self.fig.bbox)
        c.flush_events()

    def static_for_saving(self):
        for a in self.animated:  # animated artists are left out of savefig
            a.set_animated(False)

    # ---- playback ----
    def toggle(self):
        self.playing = not self.playing
        self.btn.label.set_text("Pause" if self.playing else "Play")
        self.fig.canvas.draw_idle()
        if self.playing:
            if self.i >= self.n - 1:
                self.show(0)
            self.play_t0, self.play_wall0 = self.t[self.i], time.perf_counter()
            self.timer.start()
        else:
            self.timer.stop()
            self.show(self.i)

    def on_timer(self):
        # Keep real time: show the frame for the current wall-clock time (frames are skipped if drawing is slow).
        target_t = self.play_t0 + (time.perf_counter() - self.play_wall0) * self.speed
        i = int(np.searchsorted(self.t, target_t, side="right") - 1)
        if i >= self.n - 1:
            self.show(self.n - 1)
            self.toggle()
        elif i != self.i:
            self.show(i)

    def restart_clock(self):
        self.play_t0, self.play_wall0 = self.t[self.i], time.perf_counter()

    # ---- input ----
    def on_key(self, event):
        step = {"right": 1, "left": -1, "shift+right": 10, "shift+left": -10}.get(event.key)
        if event.key == " ":
            self.toggle()
        elif step:
            self.show(self.i + step)
            if self.playing:
                self.restart_clock()
        elif event.key in ("home", "end"):
            self.show(0 if event.key == "home" else self.n - 1)
            if self.playing:
                self.restart_clock()
        elif event.key in ("up", "down"):
            self.speed = min(8.0, self.speed * 2) if event.key == "up" else max(0.125, self.speed / 2)
            if self.playing:
                self.restart_clock()
            self.show(self.i)

    def on_click(self, event):
        if event.inaxes in self.plot_axes and event.xdata is not None:
            self.show(int(np.argmin(np.abs(self.t - event.xdata))))
            if self.playing:
                self.restart_clock()


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("recording", help="recording folder, or its <name>_sync.json")
    p.add_argument("--frame", type=int, default=0, help="frame to show first")
    p.add_argument("--save", help="save the view of --frame to this image file and exit (no window)")
    args = p.parse_args()

    if args.save:
        plt.switch_backend("Agg")
    viewer = Viewer(*load_recording(args.recording))
    viewer.show(args.frame)
    if args.save:
        viewer.static_for_saving()
        viewer.fig.savefig(args.save, dpi=100)
        print(f"saved {args.save}")
    else:
        plt.show()


if __name__ == "__main__":
    main()
