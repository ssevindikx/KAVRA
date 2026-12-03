# KAVRA

**A robot arm that tidies a messy desk on natural-language commands, with all AI running locally on a Mac.**

> *Kavra* is Turkish for "grasp", in both senses: holding an object and understanding a command.

KAVRA is a Franka Emika Panda arm simulated in [MuJoCo](https://mujoco.org). You tell it what to do in plain language (*"put the notebooks on the shelf"*, *"throw away the trash"*, *"tidy up the desk"*) and it plans and carries out the task. A local LLM does the planning ([MLX](https://github.com/ml-explore/mlx)) and a local detector does the seeing ([Core ML](https://developer.apple.com/machine-learning/core-ml/)). Nothing goes to the cloud.

> **Status: early development.** The specification is complete; implementation starts with v0.1. See the [roadmap](#roadmap).

---

## The task

The arm is mounted on a desk cluttered with notebooks, pens, pencils, crumpled paper and drink cans. The clutter is randomized but driven by a **seed**, so the same seed always produces the same desk.

| Object | Goes to |
|---|---|
| Notebooks | Shelf |
| Pens and pencils | Pen holder |
| Crumpled paper, cans | Trash bin |

## How it works

The LLM never drives the joints directly. Fast, deterministic robotics code does that. The system is layered:

```mermaid
flowchart TD
    U(["<i>put the notebooks on the shelf</i>"])
    P["<b>Planner</b><br/>local LLM · MLX · GPU"]
    V["<b>Validator</b><br/>rejects invalid or unsafe actions"]
    S["<b>Skills</b><br/>pick · place · drop_in"]
    M["<b>Motion</b><br/>inverse kinematics + trajectory"]
    C["<b>Controller</b><br/>~500–1000 Hz · CPU"]
    SIM["<b>MuJoCo simulation</b><br/>CPU"]
    VIS["<b>Perception</b><br/>Core ML · Neural Engine"]
    OUT[("Metrics report<br/>+ 3D video")]

    U --> P
    P -->|"actions (JSON)"| V
    V --> S
    S --> M
    M -->|"target joint angles"| C
    C -->|"joint commands"| SIM
    SIM -->|"state / camera frames"| VIS
    VIS -->|"objects and positions"| P
    SIM -.-> OUT
    P -.-> OUT
```

The work is spread across the three compute units of Apple Silicon:

| Unit | Job |
|---|---|
| CPU | Physics simulation and control |
| GPU | Language model (MLX) |
| Neural Engine | Object detection (Core ML) |

## Measurable by design

Each run can produce:

- **A metrics report.** Task success rate, command-to-motion latency, LLM tokens/s and memory, simulation real-time factor, vision FPS, and **energy per command**. The report also records the hardware and software it ran on, so results from different Macs can be compared.
- **A 3D video.** Rendered offscreen and tied to simulation time, so the same seed produces the same video on any machine.

Benchmarks run over multiple seeds with a single command, so anyone can reproduce them on their own Mac.

## Requirements

| | |
|---|---|
| Hardware | Apple Silicon Mac (M1 or later), 16 GB RAM minimum |
| OS | macOS 14 (Sonoma) or later |
| Python | 3.12 |

Reference hardware for published numbers: MacBook Air M4, 16 GB.

## Setup

```bash
git clone https://github.com/ssevindikx/KAVRA.git kavra
cd kavra
python3.12 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

There is nothing to run yet. Entry points will be added from v0.1 on.

## Roadmap

| Version | Milestone | Status |
|---|---|---|
| v0.1 | Desk scene, Panda arm, seeded clutter, video recording | ☐ |
| v0.2 | Forward kinematics (7 joints) | ☐ |
| v0.3 | Inverse kinematics (Jacobian-based) | ☐ |
| v0.4 | Trajectories, control, simulation metrics | ☐ |
| v0.5 | Gripper and scripted tidying | ☐ |
| v0.6 | Local LLM with tool calling, first metrics report | ☐ |
| v0.7 | Sequential and relative commands | ☐ |
| v0.8 | Recovering from failed grasps and drops | ☐ |
| v0.9 | Camera-based perception with Core ML | ☐ |
| **v1.0** | **"Tidy up the desk", end to end, with benchmark and demo video** | ☐ |

The full design, scene layout, metric definitions and decision log are in [`spec.md`](spec.md).

## Repository layout

```
kavra/          Python package (sim, kinematics, control, skills, llm, vision, metrics, video)
assets/scene/   desk, shelf, pen holder, bin and object models
third_party/    unmodified third-party assets with their licenses
configs/        model and scene configuration
prompts/        system prompt and tool schema
eval/           command test set
scripts/        entry points
tests/          tests for each milestone
reports/        reference benchmark reports
```

## License

KAVRA is licensed under the [Apache License 2.0](LICENSE).

The Franka Emika Panda model comes from [MuJoCo Menagerie](https://github.com/google-deepmind/mujoco_menagerie) and is used unmodified under its own Apache-2.0 license. See [`third_party/README.md`](third_party/README.md).
