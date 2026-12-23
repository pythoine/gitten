# gitten 0.3.0 — Alphabetical repository ordering

Direct parent: user-supplied `gitten-0.2.9-readme.zip`, SHA-256 `922a4d3fdc53cdcdb01ab2448bfe3681f67490f8ddc34c626c2b844cfd7326c9`.

- Sort registered repositories case-insensitively by their display label across the welcome list, Manage Repositories (All and named profiles), Manage Profiles membership list, Add to Profile selector and previous/next repository navigation.
- Use one ordered projection of the register, with stable repository ID breaking equal-label ties. Registration order in storage, identity, profile membership, session restoration and recent-history order are unchanged.
- Renaming a label immediately repositions its entry without changing its selected identity. Both keyboard alternatives follow the same visible order and preserve the existing non-wrapping boundaries.
- Preserve the corrected root README except for the release number. No changes to relocation, main-window composition, existing commands or shortcut bindings.

---

# gitten 0.2.9 — Repository folder relocation

Direct parent: exact `gitten-0.2.8-source.zip`, SHA-256 `74937376e839e62855e5f869433b801e3db3510705cd2e09818143dfeb3d69e8`.

- Add **Relocate Folder…** between separators after Relink Folder… and before profile/removal actions in Manage Repository.
- Physically relocate the entire local repository, preserving its folder name, history, index, working files and stable registration ID. Choose an existing destination parent and confirm the exact paths; never overwrite.
- Preserve the label, profile memberships, remembered sessions, recent repository and active draft. Reopen a previously active repository at its new path.
- Use an exclusive same-filesystem rename or a verified cross-filesystem copy, with a retained recovery record and conservative rollback/cleanup on failures. Refuse unsupported or externally dependent repository layouts. Close other writers before relocating.
- No change to main window geometry, pane composition, commit controls, theme, shortcuts or existing Git operations.

---

# gitten 0.2.8 — Profile ordering, navigation and presentation corrections

Direct parent: exact `gitten-0.2.7-source.zip` SHA-256 `f557badfefacc05a6a904405672893e3e73e16a9d0f758be93522daf587772d0`.

- All Repositories stays first; named profiles are sorted case-insensitively in the shared selector, Manage Profiles and wrap-around cycling. Stored profile order, membership and session data are untouched.
- Previous Repository: Ctrl+Up / Ctrl+Left. Next Repository: Ctrl+Down / Ctrl+Right. Existing repository boundaries are retained. Previous Profile: Ctrl+Shift+Tab. Next Profile: Ctrl+Tab. New profile shortcuts use existing safe, profile-scoped session restoration and busy guards.
- Move the former Add Registered… button into the named-profile Manage Repository dropdown as Add to Profile…, immediately below the new separator and above Remove from Profile. Available even in an empty profile; All Repositories remains unchanged.
- Restore the active-repository / application / version titlebar, or application / version alone when closed.
- View menu order: Focus Changes, Focus Diff, Focus History; separator; Word Wrap, Display Font…; separator; Theme.
- Fix the dynamic shortcut inventory: discover all QAction bindings (including alternative sequences), enumerate menu actions and window-registered actions without a separate command list, and search each alternative independently. Preserve the existing searchable modeless dialog and menu categories. Known action binding changes refresh while the dialog is open.

No unrelated features, Git command changes, profile persistence changes, toolbar changes, branch/remotes or authentication redesign.

---

# gitten 0.2.7 — Complete repository profile scoping

Direct parent: exact `gitten-0.2.6-source.zip` SHA-256 `bfee32a1a809b6c102cc8419514f880ce551cfbddb78fb1ef7197a72328e73ac`.

- Keep the global named register and implicit, permanent **All Repositories** profile. Named profiles scope Manage Repositories, both recent-repository presentations, the welcome-screen register and repository navigation.
- In a named profile, **Add Registered…** adds an existing global registration; **Register Repository…**, Open, Clone and Initialise include the registration in that profile. **Remove from Profile** removes only membership. Global unregister remains in All Repositories.
- Remember each profile's last-open repository by stable registry ID, including All Repositories. Switching restores a valid remembered member or opens the welcome screen; explicit Close clears only the current profile's remembered repository. Removing an active membership closes its session; deleting the selected profile restores the All Repositories session.
- Migrate existing memberships and the legacy last-open path without assigning an unrelated repository to a named profile. Filter shared recent history by membership; clearing it in a named profile removes only its scoped entries from the shared MRU history.
- Retain the Repository menu, both logo selectors, toolbar, shortcuts, display font, word wrap, titlebar, Git/authentication semantics, manual README and all unrelated dialogs.

---

# gitten 0.2.6 — Profiles, display preferences and shortcut corrective

Direct parent: user-supplied `gitten-0.2.5-manual.zip` SHA-256 `3e31652c112e8623149cc5e9aec4d1373665b9f27f890111c7788cd53eb63638`.

- Add persistent named **Profiles** as explicit sets of registered repositories. **All Repositories** remains the implicit unfiltered view. Profiles are selectable from **Repository → Profile** and by clicking either gitten logo; **Manage Profiles…** creates, renames, removes and assigns repository membership without opening or modifying repositories.
- Profile selection filters only the registered-Repositories presentation and Ctrl+Up/Ctrl+Down navigation. Recent Repositories, the active Git repository, Git commands and inactive repository folders remain untouched.
- Repository menu groups **Remotes…** and **Branches…** together, then places the **Profile** selector between separators before Git Author Identity and Remote Authentication.
- Add **Manage Repositories…** immediately to the right of **Open Repository…** on the toolbar. Keep the expanding spring, then place **Refresh** immediately before **Fetch / Pull / Push** at the far right.
- Preserve **Refresh = F5**. Remap **Manage Repositories… = F9** and **Remotes… = Ctrl+R**. Commit Staged accepts both Qt control-key variants for the main Return key and keypad Enter while continuing to display `Ctrl+Enter`.
- Add persistent **View → Display Font…** and **View → Word Wrap** for textual Diff/conflict review surfaces. The 0.2.5 no-wrap default is preserved until the user enables Word Wrap.
- Main titlebar is application identity only: `gitten 0.2.6`; the active repository remains in the existing in-window repository header.
- Preserve the user's manually edited public README as the source parent; alter only the version and text required to document this scoped release.

No Git command semantics, remote-authentication behaviour, repository contents, themes or artwork are changed. `git_backend.py` and `github_auth.py` remain byte-identical to the supplied 0.2.5 parent.

---

# gitten 0.2.5 — Repository management and remote workflow adjustments

- Move Manage Repositories… directly into File immediately below Recent Repositories; remove the Repositories submenu and its radio entries. Ctrl+Up/Down continues to navigate the persistent registry directly.
- Default Add Remote to a blank Name and editable `https://github.com/` URL prefix.
- Offer Open Branches… when Pull is requested without an upstream, so the user can set or select a suitable branch before retrying.
- Keep Add, Edit, Remove and Close on one Remotes dialog row.
- Consolidate Rename Label…, Relink Folder… and Remove from gitten under Manage Repository; keep Register Repository…, Open Repository and Close on one row.

No other menu, Git, shortcut, theme or presentation changes.

---

# gitten 0.2.4 — Repository access and presentation adjustments

- Top-align the start-page logo, text and actions; let the Recent Repositories and Repositories panels consume the remaining vertical height.
- Add label/path search to Manage Repositories.
- Remap Fetch to Ctrl+F, Push to Ctrl+P, Pull to Ctrl+Shift+P, Stage to Ctrl+S and Stage All to Ctrl+Shift+S.
- Consolidate the publisher link into the About copyright line and remove About's duplicate Configuration row.
- Bold Runtime field names, retain normal-weight values and rename Preferences to Configuration.
- Move the sole runtime dependency declaration from root `requirements.txt` to `gitten/requirements.txt`, updating its build and documentation references.

No other interface, Git workflow, shutdown, theme or asset changes.

---

# gitten 0.2.3 — Orderly Qt shutdown

- Stop repository-monitor timers and suppress new background work before accepting application close.
- Drain read-only Git workers while their Qt signal receivers are still alive; if a read does not finish within five seconds, retain the live window and ask the user to retry closing.
- Explicitly process deferred deletion of the main window and its Qt children before releasing `QApplication`.
- Add regression coverage for successful and deferred shutdown paths. Git operations, shortcuts and interface layout are unchanged.

---

# gitten 0.2.2 — Default commit message

- Add Changes → Commit Message immediately before Commit Staged, after the existing separator.
- Ask every time preserves the existing workflow. Custom… saves an editable default message in preferences.
- Restore the default after a successful commit and on repository session reset. Preserve an in-progress message when changing the default.
- Remove the redundant Publisher line from the opening README section.

---

# gitten 0.2.1 — Visit Online repository link

Direct parent: gitten 0.2.0 source.

- Add a small middle dot and **Visit Online…** link immediately after the active repository name.
- Derive the browser destination from the current repository's configured remotes. Prefer origin (fetch URL, or push URL if fetch has no browser mapping), otherwise use a single unambiguous online destination.
- Support HTTP(S) Git clone URLs and SSH/Git routes for GitHub, GitLab, Bitbucket and Codeberg; strip clone suffixes, embedded user information, query strings and fragments. Local-only or unsupported/ambiguous configurations have no link.
- Reuse existing repository-state refreshes and clear the link on session reset; re-read the active repository's remotes on click before requesting desktop browser opening. External configuration-only edits are reflected on Refresh or the next state update.

No network probes, Git mutations, authentication changes, theme edits or unrelated UI changes.

---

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
