# Git rules for AI agents

Read this before any git operation in this repository. People follow the same rules.

## Branches and folders

Every branch contains the full layout of `main`. Each branch changes only its own folder, so a normal pull request puts files in the right place.

| Branch | Folder it may change |
|---|---|
| `main-scheme` | `hardware/` |
| `main-esp-code` | `firmware/` |
| `test-web-interface` | `workbench/` |
| `main-web-development` | `website/` |
| `feat/backend` | `backend/` |

Until 22 December 2026 the `main-…` branches were called `scheme`, `esp-code` and `web-development`. Do not push to the old names: that would create the deleted branches again.

For shared files (`README.md`, `AGENTS.md`, `.gitignore`, `.plans/`, `admin/`, `tools/`), create a short branch from `main`, such as `docs/update-readme`, and delete it after the merge.

Paths are relative to the repository root: firmware code goes in `firmware/src/`, not `src/`. Never move a project to the root. Git would then put new files in the root of `main`.

## Workflow

1. Start from a clean tree. If there are uncommitted changes you did not make, stop and ask.
2. Update the branch:

   ```bash
   git switch <branch>
   git pull --no-rebase origin <branch>
   git pull --no-rebase origin main
   ```

3. Make the change inside the branch's folder.
4. Run the checks below.
5. Stage files by name, not with `git add -A`. Before you commit, run `git diff --cached --stat` and confirm that every path is in the right folder.
6. Commit with a message like `feat(firmware): add CAN timeout`. Commit under the name of the person you work for and add no AI co-author lines.
7. Push the branch and open a pull request into `main`: `https://github.com/nzmnq/TechBIT/compare/main...<branch>`.
8. Merge with **Create a merge commit**. Do not squash or rebase: these branches live on, and the next pull request could conflict.

## Checks

`main` must always build. Run the checks for the folder you changed.

| Folder | Commands |
|---|---|
| `firmware/` | `pio test -e native_test` and `pio run` |
| `workbench/` | `npm ci && npm run build && npm test` |
| `website/` | `npm ci && npm run typecheck && npm run build && npm run verify` |
| `backend/` | `docker compose run --rm test` and `docker compose run --rm test ruff check --no-cache .` |
| `hardware/v2/` | `kicad-cli pcb drc --severity-error --schematic-parity <board>.kicad_pcb` |
| `tools/device_sim/` | `cd tools/device_sim && python3 build.py && python3 tests/test_sim.py` |
| `tools/drive_logger/` | `python3 -m unittest discover -s tools/drive_logger` |
| `tools/cab_ingest/` | `python3 -m unittest discover -s tools/cab_ingest -p "test_*.py"` |

The simulator compiles the firmware from `firmware/`, so run its check after firmware changes too. It needs LVGL: `cd firmware && pio pkg install -e cab_screen_v2`.

If a check fails, say so in the pull request. Do not hide it.

## Ask a person first

- Pushing straight to `main`, or to a branch someone else works in.
- Merging a pull request.
- Deleting a branch or a tag.
- Resolving a conflict in code you did not write, when it is unclear which side is right.

## Never

- Force-push, or rewrite commits that are already pushed.
- Run `git reset --hard`, `git clean` or `git checkout -- .` on changes you did not make.
- Commit secrets, customer data or `.env` files. This repository is public.
- Commit `renders/`, build output, or KiCad and FreeCAD backups (`*.FCBak`).
- Edit v2 `.kicad_sch` files by hand. Change the generator in `hardware/v2/scripts/` and run it again.

## Commits made before 17 December 2026

Branches used to keep their project in the repository root. If a local branch still has unpushed commits from that time, do not pull into it. Move them this way (example for `esp-code`):

```bash
git fetch origin
git switch -c esp-code-rescue origin/main
git merge -X subtree=firmware esp-code
```

Use `subtree=workbench` for `test-web-interface`, `subtree=website` for `web-development` and `subtree=hardware/v2` for `scheme`. Check that nothing landed in the root, then push `esp-code-rescue` and open a pull request from it.

Once it is merged, ask the person before you replace the old local branch.

## Tags

- `mvp-v1`: `main` before the reorganization.
- Tag every ordered board and every flashed firmware release, for example `hw-main-module-v2-revA` or `fw-2.4.0`.

## Progress updates

This applies to all work in this repository, not only git.

Before you start, tell the user in a sentence or two what you plan to do. While you work, give the user a short update alongside your next tool call whenever you start a major new part of the work, change your plan, or launch something slow.
