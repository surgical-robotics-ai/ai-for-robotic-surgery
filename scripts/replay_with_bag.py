#!/usr/bin/env python
"""Replay one recording driven by `ros2 bag play`: one camera video and the x, y, z plots of one arm
follow the bag's /clock, so pause, --rate, --start-offset and --loop of the bag player control the GUI.

Requires ROS 2 (rclpy, rosgraph_msgs, geometry_msgs) plus numpy, matplotlib, opencv-python-headless.

Usage (two terminals):
    python replay_with_bag.py path/to/dvrk-004-001                # left camera, PSM1
    python replay_with_bag.py path/to/dvrk-004-001 --camera right --arm PSM2
    ros2 bag play path/to/dvrk-004-001/dvrk-004-001_signals --clock 100

How it works:
  - /clock (published by `ros2 bag play --clock`) is the recording computer's time of the bag.
  - The video shows the last frame whose timestamp (<name>_video_ts.csv) is <= /clock.
  - Each measured_cp message is plotted at the /clock time when it arrives; header stamps are not
    used (dVRK kinematics headers are ~1 day off, see the dataset README).
  - When /clock jumps back (bag looped or seeked), the plots are cleared and start again.
"""

import argparse
import csv
import sys
import threading
import time
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np

from view_recording import ARMS, AXES, COLORS, Video

PAUSE_AFTER_S = 0.3   # /clock unchanged this long (wall time) -> shown as paused
BACK_JUMP_S = 0.5     # /clock going back more than this -> loop/seek, clear the plots


class ReplayState:
    """Data shared between the ROS thread (writes) and the GUI (reads)."""

    def __init__(self, arms=ARMS):
        self.lock = threading.Lock()
        self.clock_ns = None          # latest /clock
        self.clock_wall = None        # wall time when /clock last changed
        self.generation = 0           # +1 every time the plots must be cleared
        self.data = {arm: ([], []) for arm in arms}   # arm -> (clock_ns list, xyz list)
        self.frame_id = {}

    def set_clock(self, ns):
        with self.lock:
            if self.clock_ns is not None and ns < self.clock_ns - BACK_JUMP_S * 1e9:
                for t, p in self.data.values():
                    t.clear()
                    p.clear()
                self.generation += 1
            if ns != self.clock_ns:
                self.clock_wall = time.monotonic()
            self.clock_ns = ns

    def add_pose(self, arm, xyz, frame_id=""):
        with self.lock:
            if self.clock_ns is None:
                return
            t, p = self.data[arm]
            t.append(self.clock_ns)
            p.append(xyz)
            if frame_id:
                self.frame_id[arm] = frame_id

    def snapshot(self):
        with self.lock:
            data = {arm: (np.array(t, dtype=np.int64), np.array(p, dtype=float).reshape(-1, 3))
                    for arm, (t, p) in self.data.items()}
            return self.clock_ns, self.clock_wall, self.generation, data, dict(self.frame_id)


def start_ros(state, arms):
    """Subscribe to /clock and /PSMx/measured_cp in a background thread. Returns a stop function."""
    import rclpy
    from geometry_msgs.msg import PoseStamped
    from rclpy.executors import SingleThreadedExecutor
    from rclpy.qos import QoSProfile, ReliabilityPolicy
    from rosgraph_msgs.msg import Clock

    rclpy.init()
    node = rclpy.create_node("replay_with_bag")
    node.create_subscription(
        Clock, "/clock", lambda m: state.set_clock(m.clock.sec * 1_000_000_000 + m.clock.nanosec),
        QoSProfile(depth=10, reliability=ReliabilityPolicy.BEST_EFFORT))
    for arm in arms:
        def cb(m, arm=arm):
            p = m.pose.position
            state.add_pose(arm, (p.x, p.y, p.z), m.header.frame_id)
        node.create_subscription(PoseStamped, f"/{arm}/measured_cp", cb, 100)

    executor = SingleThreadedExecutor()
    executor.add_node(node)
    thread = threading.Thread(target=executor.spin, daemon=True)
    thread.start()

    def stop():
        executor.shutdown()
        node.destroy_node()
        rclpy.try_shutdown()
    return stop


def load_recording(path, camera="left"):
    path = Path(path)
    found = sorted(path.glob("*_video_ts.csv"))
    if not found:
        sys.exit(f"no *_video_ts.csv in {path}")
    name = found[0].name[:-len("_video_ts.csv")]
    with open(found[0]) as f:
        ts = np.array([int(r["ts_ns"]) for r in csv.DictReader(f)], dtype=np.int64)
    video = Video(path / f"{name}_{camera}.mp4")
    if video.n_frames != len(ts):
        print(f"warning: {camera} video has {video.n_frames} frames, {found[0].name} has {len(ts)}", file=sys.stderr)
    return name, ts, video


class ReplayViewer:
    """One camera on top, x / y / z of one arm below. Kept small so it redraws fast."""

    def __init__(self, name, ts, video, state, arm="PSM1", camera="left", offset_ms=0.0, fps=30.0, bag_hint=""):
        self.name, self.video, self.state, self.arm = name, video, state, arm
        self.ts = ts + int(offset_ms * 1e6)    # positive offset: video shown later
        self.t0 = int(ts[0])                   # t = 0 at the first video frame (as in view_recording.py)
        self.n = len(ts)
        self.i = None
        self.generation = -1
        self.bag_hint = bag_hint
        dur = (ts[-1] - ts[0]) / 1e9

        self.fig = plt.figure(figsize=(7, 8))
        self.fig.canvas.manager.set_window_title(f"{name} - replay with ros2 bag play")
        gs = self.fig.add_gridspec(4, 1, height_ratios=[3, 1, 1, 1], hspace=0.3,
                                   left=0.12, right=0.97, top=0.92, bottom=0.07)
        ax = self.fig.add_subplot(gs[0])
        self.im = ax.imshow(video.get(0))
        ax.set_title(f"{camera} camera", fontsize=10)
        ax.axis("off")

        self.lines, self.cursors, self.plot_axes = [], [], []
        for row, (axis, color) in enumerate(zip(AXES, COLORS)):
            ax = self.fig.add_subplot(gs[1 + row], sharex=self.plot_axes[0] if self.plot_axes else None)
            self.lines.append(ax.plot([], [], color=color, lw=1)[0])
            ax.set_ylabel(f"{axis} [mm]", fontsize=9)
            ax.set_ylim(-1, 1)
            ax.tick_params(labelsize=8)
            ax.grid(alpha=0.3)
            if row == 0:
                self.arm_title = ax.set_title(f"{arm} measured_cp position", fontsize=10)
            if row < 2:
                ax.tick_params(labelbottom=False)
            else:
                ax.set_xlabel("time [s]", fontsize=9)
            self.cursors.append(ax.axvline(0, color="k", lw=1))
            self.plot_axes.append(ax)
        self.plot_axes[0].set_xlim(0, dur)
        self.title = self.fig.text(0.5, 0.975, "", ha="center", va="center", fontsize=10)

        # Blitting (see view_recording.py): only the changing artists are redrawn each tick.
        self.animated = [self.im] + self.lines + self.cursors + [self.title]
        for a in self.animated:
            a.set_animated(True)
        self.bg = None
        self.fig.canvas.mpl_connect("draw_event", self.on_draw)
        self.timer = self.fig.canvas.new_timer(interval=int(1000 / fps))
        self.timer.add_callback(self.update)
        self.timer.start()
        self.update()

    def update(self):
        clock_ns, clock_wall, generation, data, frame_ids = self.state.snapshot()
        full_redraw = False

        if clock_ns is None:
            status = "waiting for /clock ..."
            i = 0
        else:
            i = int(np.clip(np.searchsorted(self.ts, clock_ns, side="right") - 1, 0, self.n - 1))
            t = (clock_ns - self.t0) / 1e9
            paused = time.monotonic() - clock_wall > PAUSE_AFTER_S
            status = f"frame {i}/{self.n - 1}   t = {t:.2f} s" + ("   (paused)" if paused else "")
            for line in self.cursors:
                line.set_xdata([t, t])

        if i != self.i:
            self.im.set_data(self.video.get(i))
            self.i = i

        tt, xyz = data[self.arm]
        x = (tt - self.t0) / 1e9
        for row in range(3):
            y = xyz[:, row] * 1000.0  # m -> mm
            self.lines[row].set_data(x, y)
            if len(y):
                full_redraw |= self.fit_ylim(self.plot_axes[row], y)
        if self.arm in frame_ids and "frame:" not in self.arm_title.get_text():
            self.arm_title.set_text(f"{self.arm} measured_cp position (frame: {frame_ids[self.arm]})")
            full_redraw = True
        if generation != self.generation:  # plots cleared after a loop/seek: reset the y limits
            self.generation = generation
            for ax in self.plot_axes:
                ax.set_ylim(-1, 1)
            full_redraw = True

        self.title.set_text(f"{self.name}      {status}")
        if full_redraw:
            self.fig.canvas.draw_idle()
        else:
            self.refresh()

    @staticmethod
    def fit_ylim(ax, y):
        """Grow the y range when new data falls outside it. Returns True if it changed."""
        lo, hi = float(np.nanmin(y)), float(np.nanmax(y))
        cur_lo, cur_hi = ax.get_ylim()
        if (cur_lo, cur_hi) == (-1, 1):   # first data
            cur_lo, cur_hi = lo, hi
        elif lo >= cur_lo and hi <= cur_hi:
            return False
        lo, hi = min(lo, cur_lo), max(hi, cur_hi)
        pad = max(0.15 * (hi - lo), 2.0)
        ax.set_ylim(lo - pad, hi + pad)
        return True

    def on_draw(self, event):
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


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("recording", help="recording folder (with <name>_left.mp4, _right.mp4, _video_ts.csv)")
    p.add_argument("--camera", choices=("left", "right"), default="left", help="video to show")
    p.add_argument("--arm", choices=ARMS, default="PSM1", help="arm to plot")
    p.add_argument("--offset-ms", type=float, default=0.0,
                   help="shift the video against the bag (positive: video later)")
    p.add_argument("--fps", type=float, default=30.0, help="GUI refresh rate")
    args = p.parse_args()

    name, ts, video = load_recording(args.recording, args.camera)
    state = ReplayState((args.arm,))
    stop = start_ros(state, (args.arm,))
    hint = f"run: ros2 bag play {Path(args.recording) / (name + '_signals')} --clock 100"
    print(hint)
    try:
        ReplayViewer(name, ts, video, state, args.arm, args.camera, args.offset_ms, args.fps, hint)
        plt.show()
    finally:
        stop()


if __name__ == "__main__":
    main()
