# KAVRA — Project Specification

> **Kavrar** — Turkish for *"it grasps"*: both the object and the command.
> A 3D robot arm simulated in MuJoCo that understands natural-language commands and carries them out using AI running fully locally on a Mac.

- **Project:** KAVRA
- **Arm model:** A1 (based on Franka Emika Panda, 7 joints + gripper)
- **Repository:** Open source, public on GitHub
- **License:** Apache-2.0 (`LICENSE`); third-party files keep their own licenses (`third_party/`)
- **Status:** Planning — no code yet
- **Last updated:** 2026-12-03

---

## 0. Working rules for agents

Most of the code in this project is written by AI agents. **All decisions are made by the project owner.** Every agent reading this file follows these rules:

1. **Don't decide — ask.** Do not make decisions on your own about architecture, library choice, folder structure, model choice, API design, or anything that conflicts with this document. Present options and a recommendation, then wait for approval.
2. **Stay in scope.** Only do the work in scope for the version being worked on (see §7). Do not add work belonging to later versions "while you're at it".
3. **Ask before adding a dependency.** If a new package is needed, propose it with a reason. Once approved, add it in two places: a compatible range in `pyproject.toml` (`dependencies`) and an exact pin (`==`) in `requirements.txt`. Development-only tools go to `requirements-dev.txt` (pinned).
4. **Don't write code for a topic whose open decision (§11) is not yet closed.**
5. **"Done" is proven by a test.** A version only counts as done when a test or demo script demonstrating its done-criterion (§7) runs successfully.
6. **Write portable code.** No absolute paths, usernames, or machine-specific settings. All paths are relative to the repository root. The project must be clonable and runnable on any machine that meets the requirements (§2).
7. **Determinism.** Anything random (scene layout, object placement, evaluation) is driven by an explicit seed. Same seed → same initial scene. Do not claim more determinism than §6.3 allows.
8. **Keep this document current.** Every decision is recorded in §10 (Decision log) with its date. When a version is finished, it is checked off in §7.

---

## 1. Goals

- Learn and implement the fundamentals of robotics (kinematics, control, trajectories) in 3D simulation.
- Control the arm with **natural language**: "put the notebooks on the shelf", "tidy up the desk".
- Run all AI **locally** (edge AI): no cloud, no internet required (once models are downloaded).
- Produce **measurable, comparable metrics** and **3D video** on every run (see §6).
- Be a documented open-source project that others can install and run on their own Mac.

### Out of scope (for now)

- Real hardware
- Cloud LLM APIs
- Reinforcement learning and imitation learning
- Platforms other than Apple Silicon (MLX and Core ML are required)

---

## 2. Requirements and setup

### Requirements

| Item | Value |
|---|---|
| Hardware | Apple Silicon Mac (M1 or later) |
| RAM | 16 GB minimum |
| OS | **macOS 14 (Sonoma) or later** |
| Python | 3.12 |

The macOS floor is the highest minimum among the dependencies. It is set by MLX (wheels from macOS 14); MuJoCo, coremltools and NumPy support macOS 11+. Re-check when a dependency is added or upgraded.

### Setup

The project works with any Python virtual environment. Standard flow:

```bash
git clone https://github.com/ssevindikx/KAVRA.git kavra
cd kavra
python3.12 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
pip install -e .
```

For development (lint and tests), install `requirements-dev.txt` instead of `requirements.txt`.

- **`pyproject.toml`** makes KAVRA an installable package and declares **compatible version ranges**.
- **`requirements.txt`** pins **exact versions** (`==`) for reproducible runs and benchmarks. `requirements-dev.txt` adds pinned development tools.
- The two must agree: every pin in `requirements.txt` must fall inside the range in `pyproject.toml`.
- The code makes no assumptions about which virtual environment it runs in.
- Model weights are not stored in the repository; they are downloaded on first run (method: see K8).

### Reference hardware

Published metrics are measured on the machine below. Results from other machines can be compared against it.

| Item | Value |
|---|---|
| Machine | MacBook Air M4, 16 GB RAM (fanless) |
| OS | macOS 27 |
| Python | 3.12 |

**Memory budget:** Targeting 16 GB, the LLM gets at most ~6–8 GB. 4-bit quantized 3–8B models are targeted; 14B and above are not used.

**Thermals:** Fanless machines throttle under sustained heavy load. The design is inference-oriented. Metric reports therefore also record measurement duration and repetition count.

---

## 3. Technology stack

| Layer | Technology | Runs on |
|---|---|---|
| Physics simulation | **MuJoCo** (Python bindings) | CPU |
| Arm model | Franka Emika Panda from **MuJoCo Menagerie** (Apache-2.0) | — |
| Language model | **MLX** (`mlx-lm`) | GPU |
| Vision | **Core ML** (object detection) | Neural Engine preferred; Core ML decides (§6.4) |
| Math | NumPy | CPU |
| Video | MuJoCo offscreen rendering + `imageio[ffmpeg]` (H.264 MP4) | CPU/GPU |

**Design intent (a hypothesis, not a guarantee):** the work is spread across Apple Silicon's three compute units: physics on the CPU, language on the GPU, vision on the Neural Engine. The units are not independent, however:

- They share the same **unified memory bandwidth**, and LLM token generation is largely bandwidth-bound.
- On a fanless machine they share the same **thermal budget**.
- MuJoCo **rendering** (video, camera images) also runs on the GPU, alongside the LLM.
- Core ML may not place the detector on the Neural Engine at all (§6.4).

How much they slow each other down is therefore **measured, not assumed** (§6.5, experiment E1).

---

## 4. Architecture

The system is layered. Upper layers are slow and "smart"; lower layers are fast and deterministic. **The LLM never controls the joints directly.**

```
User: "put the notebooks on the shelf"
   │
   ▼
[1] Planner (MLX LLM)              ~1 Hz       → structured actions (JSON)
   │
   ▼
[2] Validator                                    → rejects actions that don't match the schema or are unsafe
   │
   ▼
[3] Skill layer                                  → pick, place, drop_in, move_to, ...
   │
   ▼
[4] Motion: inverse kinematics + trajectory     → target joint angles
   │
   ▼
[5] Control                        ~500–1000 Hz → joint commands
   │
   ▼
[6] MuJoCo simulation ──→ Video recording (§6)
   │
   └──→ State / perception (from the simulator first, from the camera from v0.12) ──→ feedback to [1]

All layers ──→ Metrics collector (§6)
```

### Contract between the LLM and the arm

- The LLM produces **tool calls / JSON**, not free text. Example:
  `{"action": "pick", "object": "pen_2"}`
- Every output is validated against a schema before it reaches the arm. Invalid output → the arm does not move, and the error is fed back to the LLM.
- The exact tool (action) list is defined in v0.6 (see K10).

### Simulation while the planner runs

- **Default: the simulation pauses** while the LLM is generating. Simulated time does not advance, so the arm's behavior does not depend on how fast the LLM is. This keeps benchmarks repeatable across machines and models.
- LLM latency is measured separately in wall-clock time (§6.1).
- **Optional real-time mode** (e.g. for demo videos): the simulation keeps running and the arm holds its pose while the LLM thinks.
- Every report records which mode was used.

---

## 5. Arm and scene

### 5.1 Arm model: A1

- **Base:** Franka Emika Panda, the `franka_emika_panda` model from MuJoCo Menagerie
- **Joints:** 7 revolute joints + 2-finger gripper
- **Gripper:** maximum opening ~80 mm (constrains object sizes, see §5.2)
- **Reach:** ~855 mm; most dexterous between ~30 and ~70 cm from the base (constrains scene layout, see §5.2)
- **License:** Apache-2.0. The model files are copied into `third_party/` unchanged, together with their license and source commit (see `third_party/README.md`). KAVRA never modifies them.
- **Lighting:** the Menagerie robot XMLs contain no lights; KAVRA's scene defines its own.

**What 7 joints mean:** The arm is **redundant**: the same end-effector pose can be reached with more than one joint configuration. Inverse kinematics is therefore solved **numerically with a Jacobian-based method**, not analytically (see K6). The extra degree of freedom can be used to avoid joint limits and singularities.

**Model generations:**

| Model | Description | Status |
|---|---|---|
| **A1** | Franka Panda, simulation | Selected |
| Later | Not defined yet | — |

The letter denotes the robot type (**A** = Arm); the number denotes the arm generation.

### 5.2 Scene: the messy desk

The arm is **mounted on a desk**. The desk is cluttered with everyday objects scattered at random. The task is to tidy it up: notebooks → shelf, writing tools → pen holder, trash → bin.

#### Coordinate frame

- Origin `(0, 0, 0)`: the arm's base, on the desk surface.
- **x** points forward (towards the front edge / main camera), **y** points left, **z** points up.
- All positions below are in metres.

#### Desk and arm mount

| Item | Value |
|---|---|
| Desk size | 1.20 × 0.80 m, height 0.75 m (floor to surface) |
| Desk extent | x ∈ [-0.15, 0.65], y ∈ [-0.60, 0.60] |
| Arm mount | on the desk's centreline, **0.15 m in from the back edge** (this point is the origin), facing +x |

#### Fixed elements

| Element | Position (x, y) | Distance from base | Size | Notes |
|---|---|---|---|---|
| Shelf | (0.10, +0.48) | ~0.49 m | 0.30 × 0.20 m board, 0.15 m above the desk | Notebooks are **stacked flat** on it |
| Pen holder | (0.15, -0.45) | ~0.47 m | cylinder, inner diameter 0.09 m, height 0.10 m | Wide opening leaves margin when lowering a pen vertically |
| Trash bin | (0.45, -0.40) | ~0.60 m | desktop bin, opening 0.20 × 0.20 m, height 0.20 m | Trash is dropped from above; no precise placement needed |

**Fixed elements do not vary with the seed** (until at least v1.0). Only the scattered objects are randomized, so that failures can be attributed to the arm's skill rather than to the layout. A "hard mode" with randomized fixed elements may be added later.

```
                 back edge
  ┌─────────────────────────────────────────────┐  x = -0.15
  │                  [ARM] (0, 0)               │  x = 0
  │  ┌──────────┐                    ┌──┐       │
  │  │  SHELF   │                    │PH│       │  x ≈ 0.10–0.15
  │  └──────────┘                    └──┘       │
  │         · ·  ·    ·   ·  ·    pen holder    │
  │      ·   ╭─────────────────╮   ·  ┌─────┐   │
  │        · │   CLUTTER ZONE  │ ·    │ BIN │   │  x ≈ 0.45
  │      ·   ╰─────────────────╯   ·  └─────┘   │
  └─────────────────────────────────────────────┘  x = 0.65
   y = +0.60 (left)                     y = -0.60 (right)
                 front edge (main camera side)
```

#### Scattered objects

| Category | Count per seed | Geometry | Size | Mass |
|---|---|---|---|---|
| Notebook | 2–3 | box | 0.065 × 0.10 m, thickness 0.015–0.025 m | 60–120 g |
| Pen | 2–3 | cylinder | diameter 0.009 m, length 0.14 m | 10 g |
| Pencil | 1–2 | hexagonal prism | diameter 0.008 m, length 0.17 m | 6 g |
| Crumpled paper (trash) | 2–3 | ellipsoid | 0.04–0.06 m | 5 g |
| Drink can (trash) | 1–2 | cylinder, upright or lying on its side | diameter 0.066 m, height 0.12 m | 15 g (empty) |

Total: **8–13 objects per seed.** Colors are randomized within each category (needed for commands such as "put the blue notebook on the shelf").

#### Randomization rules

- Count, color, position and yaw (0–360°) of every scattered object come from the **seed**. Same seed → identical desk.
- **Clutter zone** is defined as the intersection of:
  1. an annulus **0.35–0.70 m** from the base, within **±55°** of the +x axis;
  2. the desk surface **inset by 0.05 m** from every edge (x ≤ 0.60, |y| ≤ 0.55);
  3. **minus** the footprint of every fixed element grown by a **0.08 m** clearance.
- The trash bin (≈0.60 m, ≈−42°) and parts of the shelf and pen holder footprints lie inside the annulus; rule 3 excludes them **by design**.
- Objects keep at least 0.02 m from each other at spawn. An object's whole footprint, not just its centre, must lie inside the clutter zone.
- Objects are spawned resting on the desk surface (no stacking at spawn).

#### Geometry and grasping

- Objects use **primitive shapes** (box, cylinder, ellipsoid, prism) for stable, fast physics. Mesh visuals for the demo video may be added later (K20); collision shapes stay primitive.
- **Notebooks** are pocket-sized (0.065 m wide) so a flat-lying notebook can be grasped **from above across its width** with the ~80 mm gripper: the fingers go down along both long edges. Realistic-sized notebooks (e.g. push-to-edge grasping) are a possible later "hard mode".
- **Pens and pencils** (K19, the hardest skill):
  1. grasp the pen from above, **near one end**, across its diameter;
  2. rotate the wrist so the pen hangs **vertically** below the fingers;
  3. move above the pen holder and lower until the pen's lower end is inside the opening;
  4. release.
  - **Fallback:** if the v0.5 success rate for pens stays below a threshold (value set with the v0.5 test, approved by the owner), pens go to a **flat pen tray** instead and the upright pen holder becomes a later "hard mode".
- **Trash** is grasped and dropped into the bin.

---

## 6. Outputs: metrics and video

Every run produces two kinds of shareable output.

### 6.1 Metrics

Every measurement is saved as a **self-describing report**, so that results from different machines can be compared.

**What is measured:**

| Group | Metric | Unit |
|---|---|---|
| Task | Success rate on the command test set | % / "18/25" |
| Task | Objects correctly put away / total objects | % |
| Task | Time per object | s |
| Task | Latency from command to motion start | ms |
| Task | Time from command to task completion | s |
| LLM | Time to first token (TTFT) | ms |
| LLM | Generation speed | tokens/s |
| LLM | Peak memory usage | GB |
| Simulation | Real-time factor (sim time / wall-clock time) | × |
| Simulation | Control loop frequency | Hz |
| Vision (v0.11+) | Inference time per frame, FPS, **compute unit actually used** | ms, FPS, CPU/GPU/ANE |
| Energy | Average power (package; CPU, GPU, ANE separately if possible) | W |
| Energy | Energy per command | J |

**Every report also includes:** machine model, chip, RAM, macOS version, Python and dependency versions, KAVRA version, LLM model and quantization, scene seed(s), date, repetition count, **whether video recording was on**, and the **simulation mode** (paused or real-time, §4).

**Official benchmarks are run with video recording off**, since rendering and encoding consume CPU, GPU and energy.

**Format:** Machine-readable JSON plus a human-readable Markdown table (exact format: see K13). Energy measurement method: see K14.

**Reproducibility:** Benchmarks run with fixed seeds, the fixed command set, and a single command. Anyone can run the same command on their own Mac and get their own report. Benchmarks run over **multiple seeds** (multiple random desks) and **multiple repetitions**, and results are reported as rates and distributions, not as single runs (see §6.3 for why).

### 6.2 3D video

The simulation is rendered offscreen and saved as MP4. No screen recording, so output quality is identical and reproducible on every machine.

| Setting | Development | Demo |
|---|---|---|
| Resolution | 1280 × 720 | **1920 × 1080** |
| FPS | 30 | 30 (60 for slow motion if needed) |
| Format | MP4, H.264 | MP4, H.264 |
| Anti-aliasing | off | on (MSAA 4×) |

- **Library:** `imageio[ffmpeg]`. It ships its own ffmpeg binary via pip, so no system ffmpeg/Homebrew is needed. (Approved; pinned in `requirements.txt` when first used.)
- **Codec:** H.264 for universal playback. H.265 is not used.
- **Frames are tied to simulation time, not wall-clock time:** one frame every 1/FPS seconds of simulated time. Playback speed is therefore the same on fast and slow machines. Whether the *content* is identical depends on §6.3.
- **Offscreen buffer:** MuJoCo's default offscreen framebuffer is 640 × 480. The scene must raise it (`<visual><global offwidth offheight>`) to at least the demo resolution, and set `offsamples` for MSAA.
- **Cameras (v0.1):**
  - `main`: in front of the desk, slightly above, 3/4 view. Used for the demo.
  - `top`: straight down over the desk. Used for debugging; candidate input for vision (v0.10+).
  - A wrist camera may be added later.
- **Overlay** (the command, the LLM's plan, live metrics) belongs to v1.0 (K20).

### 6.3 Determinism: what is and isn't guaranteed

| Part | Guarantee |
|---|---|
| Scene generation | **Exact.** The same seed gives the same initial desk on any machine (depends only on KAVRA's code and the pinned NumPy version). |
| Simulation | Repeatable on the **same machine, same MuJoCo build, same inputs**. Bit-identical results across machines or MuJoCo versions are **not** guaranteed. |
| LLM | Benchmarks use greedy decoding (temperature 0), but MLX output on the GPU is **not** guaranteed to be bit-identical across runs, machines or versions. Once the LLM is in the loop, whole runs are not guaranteed to repeat. |
| Video | Playback speed is machine-independent (sim-time frames). Content is identical only when the run itself repeats. |

Consequence: task results are always reported over multiple seeds and repetitions (§6.1).

### 6.4 Vision: known difficulties

The vision phase (v0.10–v0.12) is the largest and least certain part of the roadmap:

- **No off-the-shelf detector will work.** A COCO-trained detector (e.g. YOLO) does not recognize randomly colored boxes and cylinders as "notebooks" and "pens". The detector must be **trained on synthetic images rendered from the simulation**, with labels taken from the simulator.
- **The Neural Engine is not guaranteed.** Core ML decides which compute unit runs each layer; many detection models fall back partly or fully to the GPU or CPU. The unit actually used is measured and reported, never assumed.
- **2D detections are not 3D positions.** Getting object positions requires a **depth image** (MuJoCo can render one) plus the camera's intrinsics and extrinsics.
- Until perception is validated against ground truth, the simulator's state remains the source of truth.

### 6.5 Experiments

Beyond the task metrics, two experiments are first-class outputs of the project.

**E1: compute-unit contention.** *Hypothesis:* running the LLM (GPU), simulation (CPU), rendering (GPU) and detection (ANE/other) together slows each one down through shared memory bandwidth and thermals.

- **Scope caveat.** In the default **paused mode** (§4) the simulation stops while the LLM runs, so LLM and physics never overlap and there is no contention to measure. E1 does **not** describe default operation; in paused mode the relevant number is simply the sequential latency.
- E1 is therefore measured only where the workloads actually overlap:
  1. **Real-time mode** (§4): the simulation, control loop and rendering keep running while the LLM generates.
  2. **Synthetic concurrent load:** each workload is driven continuously on purpose (e.g. the LLM generating back-to-back while the simulation and rendering run, later the detector too), to find the worst case.
- *Measurement:* each workload alone vs. in combination; LLM tokens/s, simulation real-time factor, control loop frequency, vision FPS and power, including sustained runs on the fanless reference machine.
- Reports state which of the two setups was used. Results are presented as "what happens when the workloads overlap", never as a property of default operation.
- First measured in v0.9 (LLM + simulation + rendering), extended with vision in v0.12.

**E2: local LLM benchmark for robot planning.** Several small local models (3–8B, different families, MLX) run the **same command test set** on the **same seeds**. Goal: a reproducible answer to *"which small local LLM is best at robot task planning on a Mac?"* Candidate models and protocol: K9, K23. Delivered in v0.9.

**Failure attribution.** A single success rate would mix the model's mistakes with the arm's. Every failed command is classified using the simulator's ground truth:

| Class | Meaning | Whose fault |
|---|---|---|
| **Format** | Output is not valid JSON or violates the tool schema (after the allowed retries) | Model |
| **Plan** | Output is valid, but the plan is wrong: wrong or non-existent object, wrong destination, missing or extra steps, goal not reachable | Model |
| **Execution** | The plan is correct, but the arm fails to carry it out (grasp slip, drop, IK failure, collision) | Arm / skills |

How plans are judged:

- **Oracle execution.** Each plan is also run through an **oracle executor** that applies actions perfectly (e.g. moves objects to their destination kinematically, without physics). Plan correctness is decided by whether the **final state satisfies the command's goal** (e.g. "every notebook is on the shelf"), not by matching one expected action sequence, because several plans can be correct.
- **Physical execution.** The same plan is then executed by the real arm in the simulation.

**Reported per model:**

| Metric | Isolates |
|---|---|
| Format-valid rate | the model's ability to follow the schema |
| Plan success rate (oracle execution) | **the model's planning ability, independent of the arm** |
| End-to-end success rate (physical execution) | the whole system |
| Failure breakdown: format / plan / execution | where failures come from |
| Recovery rate (v0.8 feedback loop) | the model's ability to fix failures it caused or observed |
| Latency (TTFT, end-to-end), tokens/s, peak memory, energy per command | cost |

The headline ranking of models uses the **plan success rate under oracle execution**. End-to-end numbers are reported alongside, with the execution-failure share shown explicitly, so arm failures are never counted against a model.

### Distribution across the roadmap

| Version | Output |
|---|---|
| v0.1 | Video recording (raw, no overlay) |
| v0.4 | Simulation metrics |
| v0.6 | LLM metrics, energy measurement, command test set score, first report format |
| v0.9 | E2: multi-model LLM benchmark; E1: contention without vision |
| v0.11 | Vision metrics, compute unit used |
| v0.12 | E1 extended with vision |
| v1.0 | Full benchmark with a single command + demo video with overlay |

---

## 7. Roadmap

Each minor version is one step on the roadmap. A version is finished only when its **done-criterion** is demonstrated by a test or demo.

### Phase 1: Foundations (no AI)

| Version | Scope | Done-criterion | Status |
|---|---|---|---|
| v0.1 | Desk scene + Panda + seeded clutter generator + video recording | The arm is shown mounted on the desk with shelf, pen holder, bin and randomly scattered objects; the same seed gives the same desk; joints can be moved by hand; a short MP4 is saved | ☐ |
| v0.2 | Forward kinematics (7 joints) | End-effector position and orientation computed by KAVRA match MuJoCo's values to mm precision | ☐ |
| v0.3 | Inverse kinematics (Jacobian-based) | The end-effector reaches a given target pose without violating joint limits (tolerance: see K6) | ☐ |
| v0.4 | Trajectory + control + simulation metrics | The arm moves smoothly from A to B and holds its pose against gravity; real-time factor is reported | ☐ |
| v0.5 | Gripper + scripted tidying | One object from each category (notebook, pen, trash) is picked up and put in its correct place, with no drops | ☐ |

### Phase 2: Language (MLX)

| Version | Scope | Done-criterion | Status |
|---|---|---|---|
| v0.6 | Local LLM + tool calling + metrics report | "Throw the crumpled paper in the trash" → the arm does it; LLM and energy metrics appear in the report | ☐ |
| v0.7 | Sequential, categorical and relative commands | "Put all the notebooks on the shelf", "put the leftmost pen in the pen holder" work | ☐ |
| v0.8 | Feedback loop | If an object is dropped or a grasp fails, the model notices and retries | ☐ |
| v0.9 | Local LLM benchmark (E2) + contention measurement (E1, no vision) | Several candidate models run the same command set on the same seeds with one command; a comparison report (success, latency, tokens/s, memory, energy) is produced | ☐ |

### Phase 3: Vision (Core ML)

| Version | Scope | Done-criterion | Status |
|---|---|---|---|
| v0.10 | Synthetic data: camera(s), RGB + depth rendering, automatic labels from the simulator | A labeled dataset is generated from seeds with one command; labels are verified visually on samples | ☐ |
| v0.11 | Detector training + Core ML conversion | The detector reaches the accuracy target (K16) on held-out seeds; runs as Core ML; the compute unit actually used is reported | ☐ |
| v0.12 | 2D → 3D perception in the loop | Object positions from camera + depth are within tolerance of ground truth; the planner runs on perceived state instead of simulator state; E1 extended with vision | ☐ |
| **v1.0** | End-to-end + benchmark + demo video + README | "Tidy up the desk" works on random desks; one command produces the report and the video; installation verified on a clean machine following the setup instructions | ☐ |

### Afterwards (not yet planned)

- Voice commands (Whisper on MLX)
- Teaching a skill with RL
- Real hardware

---

## 8. Versioning

### Two separate axes

| Axis | Meaning | Example |
|---|---|---|
| Arm model | Physical design | A1 |
| Software version | What the code can do (SemVer) | v0.6.0 |

Written together: **KAVRA-A1 · v0.6**

### SemVer rules

- `0.x.y`: development phase, interfaces may change
- **MINOR** (0.3 → 0.4): a roadmap step is completed
- **PATCH** (0.4.0 → 0.4.1): a fix or improvement within the same step
- **1.0.0**: first full end-to-end demo

### Versioned things besides code

In an AI project, behavior is not determined by code alone. The following also live in files and are tracked by git:

1. **System prompt and tool schema.** Kept in separate files (`prompts/`), never embedded in code as strings.
2. **Model configuration.** Model name, quantization and generation parameters are written in a config file (`configs/`).
3. **Command test set.** A list of commands with their expected outcomes (`eval/`). Run on every version and the score recorded. Starts with v0.6.
4. **Dependencies.** Pinned in `requirements.txt` (`==`).
5. **Reference metric reports.** For every version, the report from the reference hardware is kept (`reports/`), so improvements or regressions between versions are visible.

### Records

- `CHANGELOG.md`: what was added and what was learned in each version
- Git tags: `vX.Y.Z` for each version

---

## 9. Repository layout

```
kavra/                      repository root
├── README.md               project overview for visitors
├── spec.md                 this document
├── LICENSE                 Apache-2.0
├── CHANGELOG.md
├── pyproject.toml          package metadata, version ranges, ruff/pytest config
├── requirements.txt        exact pins for runtime dependencies
├── requirements-dev.txt    exact pins for development tools (+ requirements.txt)
├── .gitignore
├── .github/workflows/      CI
├── kavra/                  Python package (version in kavra/__init__.py)
│   ├── sim/                scene loading, seeded clutter generator, simulation loop
│   ├── kinematics/         forward and inverse kinematics
│   ├── control/            trajectories and controllers
│   ├── skills/             pick, place, drop_in, ...
│   ├── llm/                MLX planner and action validator
│   ├── vision/             camera and Core ML detection
│   ├── metrics/            metric collection and reports
│   └── video/              offscreen rendering and MP4 export
├── assets/scene/           KAVRA's own MJCF: desk, shelf, pen holder, bin, objects
├── third_party/            unmodified third-party assets with their licenses
│   └── mujoco_menagerie/franka_emika_panda/
├── configs/                model and scene configuration
├── prompts/                system prompt and tool schema
├── eval/                   command test set
├── scripts/                entry points (view, record, benchmark, ...)
├── tests/                  tests proving each version's done-criterion
├── reports/                reference metric reports (committed)
└── outputs/                per-run videos and reports (git-ignored)
```

New top-level folders require approval (§0, rule 1).

### Continuous integration

- GitHub Actions on an Apple Silicon macOS runner, Python 3.12, on every push to `main` and every pull request.
- Steps: install pinned dev requirements and the package, `ruff check`, `ruff format --check`, `pytest`.
- Hosted runners may not provide the GPU/Neural Engine access that MLX and Core ML need. Tests that require them are marked and run locally; CI runs the rest. (Marking convention is set when the first such test appears.)
- The package version lives in `kavra/__init__.py` (`__version__`) and is bumped with each release tag.

---

## 10. Decision log

| Date | Decision |
|---|---|
| 2026-12-03 | Project name **KAVRA**, first arm model **A1** |
| 2026-12-03 | Simulator: **MuJoCo**, 3D |
| 2026-12-03 | AI fully local: **MLX** for language, **Core ML** for vision |
| 2026-12-03 | Main interaction: **natural-language commands** |
| 2026-12-03 | Phase order: foundations → language → vision |
| 2026-12-03 | Agents write the code; the project owner makes the decisions |
| 2026-12-03 | A1 = **Franka Emika Panda** (MuJoCo Menagerie, Apache-2.0). *Supersedes the earlier decision to write a 3-joint arm from scratch in MJCF.* |
| 2026-12-03 | Project is **open source**, public repository on GitHub |
| 2026-12-03 | The project is portable: no machine-specific paths or virtual environment assumptions |
| 2026-12-03 | Outputs: shareable **metric reports** (time, speed, energy, performance) and **3D video** |
| 2026-12-03 | **K2 closed:** minimum macOS 14, set by MLX; re-checked when dependencies change |
| 2026-12-03 | **K3 closed:** the project owner copies the Panda files from MuJoCo Menagerie into `third_party/` unchanged, with the license and source commit recorded |
| 2026-12-03 | **K4 closed:** repository layout as in §9 |
| 2026-12-03 | Scene: **messy desk**. Arm mounted on a desk, seeded random clutter; notebooks → shelf, pens → pen holder, trash → bin |
| 2026-12-03 | Specification is written in **English** |
| 2026-12-03 | **K1 closed:** project license is **Apache-2.0** |
| 2026-12-03 | Panda files copied from Menagerie commit `fb36886` (2026-11-02), verified by blob hash |
| 2026-12-03 | **K5 closed:** scene layout as in §5.2; fixed elements do not vary with the seed |
| 2026-12-03 | **K15 closed:** video settings as in §6.2 (720p dev / 1080p demo, 30 FPS, H.264, `imageio[ffmpeg]`, sim-time frames, official benchmarks with video off) |
| 2026-12-03 | **K18 closed:** primitive collision shapes; pocket-sized notebooks grasped from above across their width |
| 2026-12-03 | Review fixes: arm mount described as 0.15 m in from the back edge; clutter zone clipped to the desk (0.05 m inset) and fixed-element footprints excluded by design; determinism claims limited (§6.3); compute-unit split stated as a hypothesis to measure (E1) |
| 2026-12-03 | **K19 closed:** pens are grasped near one end, turned vertical and lowered into the pen holder; fallback to a flat pen tray if the v0.5 success rate is below a threshold |
| 2026-12-03 | **K21 closed:** the simulation pauses while the LLM runs (default); optional real-time mode; mode recorded in every report |
| 2026-12-03 | E1 is measured only where workloads overlap (real-time mode or synthetic concurrent load), never presented as a property of default paused operation |
| 2026-12-03 | E2 attributes every failure to format, plan or execution; models are ranked by plan success under an oracle executor, with end-to-end results reported alongside |
| 2026-12-03 | **K22 closed:** `pyproject.toml` (setuptools, ranges) + `requirements.txt` (exact pins) + `requirements-dev.txt`; CI with ruff and pytest on GitHub Actions (`macos-15`) |
| 2026-12-03 | **Local LLM benchmark (E2)** becomes a first-class output, delivered in v0.9 before vision. Vision moves to v0.10–v0.12 and is split into synthetic data, detector training/Core ML, and 2D→3D perception |

---

## 11. Open decisions

Must be closed before the related version. Agents present options and a recommendation; they do not decide.

| # | Topic | Related version | Status |
|---|---|---|---|
| K1 | Project license | Start | **Closed** → Apache-2.0 |
| K2 | Minimum macOS version | Start | **Closed** → macOS 14 |
| K3 | How the Panda model enters the repository | v0.1 | **Closed** → copied into `third_party/` |
| K4 | Folder and module structure | v0.1 | **Closed** → §9 |
| K5 | Scene layout | v0.1 | **Closed** → §5.2 |
| K6 | IK method (e.g. damped least squares), use of redundancy, position/orientation tolerance | v0.3 | Open |
| K7 | Control method: the model's built-in position actuators, or torque + our own PID? | v0.4 | Open |
| K8 | How model weights are downloaded and stored | v0.6 | Open |
| K9 | LLM candidates: default model for v0.6; candidate set (families, sizes, quantization) for the E2 benchmark | v0.6, v0.9 | Open |
| K10 | Tool (action) list and JSON schema | v0.6 | Open |
| K11 | Command interface: terminal or a simple UI? | v0.6 | Open |
| K12 | Command test set format and success criterion | v0.6 | Open |
| K13 | Exact metric report format and storage location | v0.4 | Open |
| K14 | Energy measurement method (e.g. `powermetrics` requires admin rights; tools that don't need it also exist) and its accuracy | v0.6 | Open |
| K15 | Video settings and library | v0.1 | **Closed** → §6.2 |
| K16 | Vision pipeline: detector architecture, synthetic data volume, accuracy target, Core ML conversion, 2D→3D method and tolerance | v0.10–v0.12 | Open |
| K17 | v1.0 demo scenario | v1.0 | Open |
| K18 | Object geometry and notebook grasping | v0.1, v0.5 | **Closed** → §5.2 |
| K19 | Pen → pen holder strategy | v0.5 | **Closed** → §5.2 (fallback threshold set with the v0.5 test) |
| K20 | v1.0 visual polish: video overlay scope, mesh visuals for objects | v1.0 | Open |
| K21 | Simulation behavior while the LLM runs | v0.6 | **Closed** → §4 (pause by default) |
| K22 | Repository hygiene: packaging, CI | v0.1 | **Closed** → §2, §9 |
| K23 | Benchmark protocol for E1/E2: repetitions, warm-up, cool-down between runs on the fanless machine, aggregation; E1 synthetic-load design; E2 failure classification rules, goal predicates per command, oracle executor scope, number of retries allowed for format errors | v0.9 | Open |
