# Project Git Auto-Push & Safe Undo (PLAYWRITE AUTOMATION Only)

- **AUTO-PUSH (THIS PROJECT ONLY):** After staging only exact modified/created files and creating a verified local commit, run `git push` to the current tracking branch (`origin/main`). Never use `git push --force`, `--no-verify`, `-n`, `git add .`, or `git add -A`.
- **SAFE `/undo`:** Follow the global `/undo` workflow (list last 5 commits numbered 1–5, wait for selection, run `git revert --no-edit <selected-id>`, abort on conflict). Because this project explicitly allows normal `git push`, push the revert commit to `origin/main` and report the new revert commit ID with `git log -1 --stat`.
- **RELEASES:** Only create and push a `v*` tag when the user explicitly asks to build/publish a new `.exe` release.
