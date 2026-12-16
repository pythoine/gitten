# gitten 0.2.0 — Help menu parity

Direct parent: gitten 0.1.9 source.

- Help order: Documentation (F1), separator, Git Terminology… (Shift+F1), Keyboard Shortcuts (Ctrl+Shift+/), separator, GitHub Repository, Raise an Issue, separator, Runtime…, About gitten.
- Documentation opens the local canonical root README.md using the existing desktop services convention, including the bundled copy for frozen/AppImage distributions.
- GitHub links open the canonical repository and its new-issue page.
- Dynamic Keyboard Shortcuts and Runtime dialog implementations remain unchanged. The live menu actions automatically supply the added shortcuts.

No other application workflow or appearance changes. The frozen build specification includes the canonical README, and the embedded AppImage builder version is aligned with this release.

---

# gitten 0.1.9 — action corrective

Direct parent: gitten 0.1.8 source.

- Remove the redundant Help → Git Version command; Git Version remains in Runtime.
- Clone Repository…: Ctrl+Shift+D.
- Open Repository Folder: Ctrl+Shift+O.

The dynamic Keyboard Shortcuts dialog is unchanged. No other action, shortcut, workflow or appearance changes.

---

# gitten 0.1.8 — repository keyboard crash corrective

Direct parent: gitten 0.1.7 source.

- Remove the application-wide Python event filter introduced in 0.1.7.
- Retain Ctrl+Up and Ctrl+Down as native window actions, with a dedicated, type-checked override filter installed only on the main workspace input controls and their viewports.
- Generic/non-key events, unrelated modifiers, disabled actions and deleted-wrapper runtime errors are not handled by that filter. The existing registration order, boundaries, busy guard and repository-open path remain unchanged.
- Add targeted safety and keyboard-routing regressions. No other workflow, UI, identity or Git backend changes.

---

# gitten 0.1.7 — requested repository and dialog corrective

Direct parent: gitten 0.1.6 source.

- Runtime explicitly labels Git Version and uses the same existing probe as Help → Git Version; Git rows are refreshed when the open Runtime dialog is requested again.
- Ctrl+Up and Ctrl+Down switch to previous and next registered repository in registration order, stopping at the ends; from no active repository, Down selects first and Up selects last. No extra menu rows.
- Replace the static shortcuts dialog with the supplied Nuxpad 2.4.0 modeless, searchable live shortcut table and menu filter. Only Gitten's commands and current appearance infrastructure are adapted. The two Nuxpad dialog-only dark/light stylesheet sections are transplanted; existing global themes are untouched, System remains native.
- Branches: one row, Switch / New / Rename / Delete / Upstream… / Close. Upstream… exposes the existing Set Upstream… and Remove Upstream operations, with original selection guards. Remove the Branches-only Refresh button.

No unrelated functional changes.

---

# gitten 0.1.6 — repository access and presentation corrective

Direct parent: gitten 0.1.5 source.

- Open and Register offer to initialise an existing plain folder, keeping the actual Git error visible. Explicit Yes is required; default No, no commits or staging. Newly initialised repositories use main.
- Quiet startup restoration, relinking a registered repository, other Git failures, and folders containing existing Git metadata do not offer initialisation.
- The registered repository menu uses an exclusive Qt action group, keeping the active radio selection truthful even after a failed switch.
- Restore the application action label Exit and the separator immediately above it. Close Repository is unchanged.
- Manage Repositories shortcut becomes Ctrl+R; the keyboard shortcuts dialog and README match.
- Keep the logo and current repository identity in the workspace header; remove only the redundant adjacent gitten label.

---

# gitten 0.1.5 — Repository registration and session corrective

Direct parent: supplied gitten 0.1.4 source.

- Register existing Git repositories in File → Repositories → Manage Repositories… without opening them. Registrations persist immediately. Successful Open, Clone and Initialise register automatically by canonical repository root.
- Fix registration crash: GitRepository.discover returns a Path; its .root is a filesystem-anchor string, not the repository path.
- Clear the previous repository's diff, history, staged/working selections, commit input, branch control and monitor on a repository change. Ignore stale worker results and failures.
- File menu ordered as requested; Fetch/Pull/Push are pushed to the far right of the toolbar.
- Initialise uses main for new repositories; existing branch names and cloned remote defaults are preserved.
- Main title uses repository name followed by gitten and version; Qt display name matches the suffix to prevent native duplicate app-name decoration.

Only requested workflow and initialisation behaviour changed. Remote/authentication logic is untouched.

---

# gitten 0.1.4 — Repository workspace UI

0.1.4 is derived directly from the accepted gitten 0.1.2 source. The rejected 0.1.3 GitHub Release integration is not a parent and is not included.

## Main workspace

- Removes the main Changes/History tab widget. The working area is now three permanent horizontal panes: **Changes | Diff | History**.
- History remains fully functional on the right of Diff; selecting commits/files continues to drive the shared Diff pane.
- Automatic Changes refresh preserves a History-driven Diff instead of stealing the review context.
- Adds compact official gitten branding at the upper-left of the repository workspace.
- Main titlebar now includes the application version and, while a repository is open, the repository name.

## Repository access

- Keeps **Recent Repositories** as the automatic open-history list.
- Adds a separate persistent **Repositories** register adapted from MaqaronyDesk/RiqatonyDesk's registered-folder model.
- Registered Repositories can be added, labelled, relinked after a folder move, removed from gitten without deleting anything, and opened directly.
- Inactive registered repositories are not scanned or watched.
- The start page shows Recent Repositories and registered Repositories side-by-side.

## Toolbar and shortcuts

- Removes the ineffective repository-toolbar separator and adds real native spacing between commands.
- Adds shortcuts for Open/Clone/Initialize/Close/Manage Repositories, Fetch, Branches, Remotes, Commit, pane focus and Keyboard Shortcuts.
- `Ctrl+1`, `Ctrl+2`, and `Ctrl+3` focus Changes, Diff, and History.
- Keyboard Shortcuts is transplanted to the compact Nuxpad dialog convention.

## Help presentation

- About is transplanted to the Nuxpad modeless About convention: approved 112px logo, app/version, **Friendly. Fast. Focused.**, concise description, repository, Python/PyQt6 attribution, configuration path, publisher link, GPL notice, and OK.
- Branches and Remote Authentication retain the accepted 0.1.2 presentations.

## Frozen Git behaviour

No Git command semantics are changed. `git_backend.py` and `github_auth.py` remain the accepted implementations; Pull remains `--ff-only`, force Push remains absent, and Remote Authentication still uses the existing graphical GitHub CLI integration.
