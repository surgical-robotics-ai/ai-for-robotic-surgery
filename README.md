# ICRA 2026 Competition Data: Human Teleoperation Challenge 

<p align="center">
  <img src="figures/viewer.png" alt="Recording viewer: left and right camera videos with PSM1 and PSM2 positions" width="400">
</p>

<h3 align="center">
  <a href="https://surgical-robotics-ai.github.io/icra-competition-2026/index.html">Competition website</a> |
  <a href="https://zenodo.org/records/25463017?preview=1">Data repository</a>
</h3>

Human teleoperation data from the ICRA 2026 competition *AI for Robotic Surgery*. Participants used a
Quest 3 headset to teleoperate two PSMs and transfer as many pegs as possible within a 3-minute
time limit, on a physical **dVRK** and in the **AMBF** simulator.

## Data

## Install

There are two ways to explore a recording downloaded from Zenodo. Both use the same Python packages:

```bash
python3 -m venv .venv            # on a ROS 2 computer: python3 -m venv --system-site-packages .venv
source .venv/bin/activate
pip install -r requirements.txt
```

The ROS 2 replay also needs a ROS 2 install (tested target: Ubuntu 24.04 + Jazzy). Create the venv with
`--system-site-packages` so it can see `rclpy` and the ROS messages, and source ROS first
(`source /opt/ros/jazzy/setup.bash`). If no plot window opens on Ubuntu, install Tk:
`sudo apt install python3-tk`.

## Scripts

### 1. Without ROS 2: `view_recording.py`

Works on any computer (macOS, Linux, Windows). Plays the left and right videos with the x, y, z
position of PSM1 and PSM2 from `<name>_sync.json` and `<name>_topics_header.json`, with play/pause, frame stepping and a slider.

```bash
python scripts/view_recording.py path/to/dvrk-004-001
```

| Key | Action |
|---|---|
| space | play / pause |
| left / right | previous / next frame (shift: 10 frames) |
| up / down | faster / slower playback |
| home / end | first / last frame |
| click a plot | jump to that time |

### 2. With ROS 2: `replay_with_bag.py`

The GUI is driven by `ros2 bag play` of the recording's `<name>_signals` bag: one camera video
follows the bag's `/clock`, and the position of one arm is plotted as the messages arrive
(default: left camera and PSM1; change with `--camera right` and `--arm PSM2`). Use the bag player
to pause (space), change speed (`--rate`, arrow keys), start later (`--start-offset`) or loop
(`--loop`). Meanwhile, the same topics are available to any other ROS 2 node.

```bash
# Terminal 1: the GUI (waits for /clock)
python scripts/replay_with_bag.py path/to/dvrk-004-001
# Terminal 2: the bag drives the GUI
ros2 bag play path/to/dvrk-004-001/dvrk-004-001_signals --clock 100
```

`--clock 100` makes the bag player publish its playback time on `/clock` 100 times per second;
without it the GUI does not move. Each video frame is shown when `/clock` reaches its timestamp in
`<name>_video_ts.csv`. `--offset-ms` shifts the video against the bag (positive: video later).

