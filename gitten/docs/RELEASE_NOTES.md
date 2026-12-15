# gitten 0.0.9 — Recovery, Conflicts, History & Identity

0.0.9 advances from exact issued gitten 0.0.8 (SHA-256 `259d0c50be43a15caee7ae68d94a72699c705b0ff95af09a1338be40c84c6886`).

## Git identity

- Adds **Repository → Git Identity…** for effective `user.name` / `user.email` inspection and source display.
- Supports repository-local and global identity configuration through the system `git config` command; gitten does not edit Git configuration files directly.
- Repository-local identity overrides can be removed to return to the global identity.
- A commit rejected by Git for missing author identity now offers **Configure Identity…** and can retry the pending commit after a successful save.

## Multi-select working changes

- The Changes tree now uses extended selection.
- Stage and Unstage operate on all eligible selected paths in one action.
- Discard supports a safely eligible multi-selection with one confirmation and a batch path summary.
- Individual hunk operations remain deliberately single-file/single-hunk.

## Conflict workflow

- **Resolve Conflict…** opens a conflict inspector for one selected conflict.
- The inspector exposes Git's Base / Ours / Theirs stages plus the current working file without attempting an automatic merge.
- The edited working file can be staged as resolved.
- Supported in-progress merge/cherry-pick/revert/rebase states can be continued or confirmation-aborted through system Git.

## History and recovery

- History now lists files changed by the selected commit.
- Selecting a historical file shows its commit-specific patch.
- **Restore File…** writes the selected historical version into the working tree without committing it automatically.
- **Revert Commit…** uses `git revert --no-edit` to create a new history-preserving inverse commit; no hard reset is introduced.

## Responsiveness

- Status refresh, diff generation and history/detail loading have worker-thread paths so read-heavy local Git calls no longer need to block the GUI thread.
- Restore and Revert execute through the same bounded local-worker mechanism.
- Existing network Clone/Fetch/Pull/Push continues to use `QProcess`.

## Scope boundaries

0.0.9 does not add interactive rebase, general merge creation UI, cherry-pick initiation, stash management, force push, remote-branch deletion, submodules, worktrees, GitHub APIs, mounted-drive behavior or automatic commits.
