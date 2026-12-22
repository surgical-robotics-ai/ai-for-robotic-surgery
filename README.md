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

Each recording is one zip on [Zenodo](https://zenodo.org/records/25463017). See [available data](docs/available_data.md) for the list of recordings and their transferred pegs. Download one with:

```bash
./scripts/zenodo_download.bash dvrk-004-001.zip data/   # file name as listed on the Zenodo page
cd data && unzip dvrk-004-001.zip
```

Run `./scripts/zenodo_download.bash -h` for options. To download all recordings, use `./scripts/zenodo_batch_download.bash data/`.

Each zip contains:

| File | Content |
|---|---|
| `<name>_left.mp4` | Left camera video (H.264, CRF 18: near lossless) |
| `<name>_right.mp4` | Right camera video, same frames and timestamps as left |
| `<name>_video_ts.csv` | Timestamp of every frame. Required to sync with robot data  |
| `<name>_sync.json` | Sampled robot data for each video frame |
| `<name>_signals/` | ROS 2 bag (MCAP) with all original robot messages |

## Install

There are two ways to explore a recording downloaded from Zenodo. Both use the same Python packages:

```bash
python3 -m venv .venv            
source .venv/bin/activate
pip install -r requirements.txt
```

The ROS 2 replay also needs a ROS 2 install (tested target: Ubuntu 24.04 + Jazzy). 

## Scripts

Two alternatives to explore data are provided.

### 1. Python only: `view_recording.py`

Plays the left and right videos with the x, y, z
position of PSM1 and PSM2 from `<name>_sync.json`, with play/pause, frame stepping and a slider.

```bash
python scripts/view_recording.py path/to/dvrk-004-001
```

### 2. With ROS 2: `replay_with_bag.py`

The GUI is driven by `ros2 bag play` of the recording's `<name>_signals` bag. Use the bag player
to pause (space), change speed (`--rate`, arrow keys), start later (`--start-offset`) or loop
(`--loop`). Meanwhile, the same topics are available to any other ROS 2 node.

```bash
# WARNING: Source ros jazzy in every terminal and activate your python venv
# Terminal 1: the GUI (waits for /clock)
python scripts/replay_with_bag.py path/to/dvrk-004-001
# Terminal 2: the bag drives the GUI
ros2 bag play path/to/dvrk-004-001/dvrk-004-001_signals --clock 100
```

`--clock 100` makes the bag player publish its playback time on `/clock` 100 times per second;
without it the GUI does not move. Each video frame is shown when `/clock` reaches its timestamp in
`<name>_video_ts.csv`. `--offset-ms` shifts the video against the bag (positive: video later).

