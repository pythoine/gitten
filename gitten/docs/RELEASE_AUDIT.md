# gitten 0.0.9 — Recovery, Conflicts, History & Identity audit

## Scope

0.0.9 is limited to Git identity management and commit recovery, multi-select Changes actions, explicit conflict inspection/resolution support, history recovery/revert, local blocking-read responsiveness, related documentation/version/QA and manifest bookkeeping.

## Frozen / excluded

- Official logo and application-owned Dark/Light/System artwork/resources are not redesigned.
- Clone/remotes/branch/upstream behavior remains cumulative.
- Pull remains `--ff-only`; force push is absent.
- No mounted-drive/GitHub Drive work.
- No advanced interactive rebase, stash manager, submodules/worktrees or provider APIs.

## Safety decisions

- Identity writes always go through system `git config`; gitten never hand-edits `.gitconfig` or `.git/config`.
- Conflict inspection never auto-selects ours/theirs and never rewrites the working file.
- Restore writes one historical file to the working tree and does not commit automatically.
- Revert creates a new commit; `git reset --hard` is not introduced.
- Multi-select Discard requires all selected rows to be ordinary unstaged/untracked changes and remains confirmation-gated.
