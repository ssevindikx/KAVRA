# Third-party assets

Files in this folder are **not** covered by KAVRA's license. Each keeps its original license.

## Franka Emika Panda (MuJoCo Menagerie)

| | |
|---|---|
| Source | https://github.com/google-deepmind/mujoco_menagerie |
| Folder | `franka_emika_panda/` |
| License | Apache-2.0 (see `mujoco_menagerie/franka_emika_panda/LICENSE`) |
| Commit | [`fb36886b3023db08c198264e1e9956ab202c3e3b`](https://github.com/google-deepmind/mujoco_menagerie/tree/fb36886b3023db08c198264e1e9956ab202c3e3b/franka_emika_panda) (2026-11-02) — all 80 files verified against this commit by git blob hash |
| Local path | `third_party/mujoco_menagerie/franka_emika_panda/` |

The folder is copied as-is, including its `LICENSE`, `README.md` and `assets/`. KAVRA does not modify these files; scene changes live in `assets/scene/`.

Note: as of this commit, Menagerie defines lights in the scene XMLs, not in the robot XMLs. KAVRA's own scene (`assets/scene/`) must therefore define its own lighting.
