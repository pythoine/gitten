# gitten 0.3.0 — Alphabetical ordering QA

- Register repositories in deliberately unsorted order, using display labels different from folder basenames and mixed letter case. Test deterministic equal-label ties, rename, relink and persistence round-trip without mutating stored registration order or IDs.
- Verify All Repositories and scoped welcome/manager views, search filtering, full Manage Profiles membership list and Add to Profile candidate order. Verify selection and membership survive rename; profile membership checkbox states remain correct.
- Exercise both actual Ctrl+Up/Down and Ctrl+Left/Right alternatives in global and named sessions, including no-active state, non-wrapping endpoints and busy guard. Preserve named-profile remembered sessions.
- Verify both Recent Repositories presentations retain chronological MRU order under global and scoped browsing.
- Repeat the complete inherited relocation and UI suite, package checks, executable modes and manifest verification on the fresh source extraction. Verify that the root README differs from the supplied baseline only by the version.

---

# gitten 0.2.9 — Relocation QA

- Confirm exact Manage Repository action order and separators in All Repositories and named profiles; ensure active/inactive selection, cancellation and busy guards.
- Move a repository with staged, unstaged and untracked files; preserve index, metadata, label, stable ID, profile membership, recents, active session, commit draft and main-window composition.
- Exercise same-device rename and real cross-device copy, including content integrity, symlinks, hard links and extended attributes where supported.
- Refuse collisions, unsafe paths, Git locks, linked worktrees, external metadata and dependent layouts. Simulate verification failure, configuration-write failure and interrupted copy/cleanup; ensure no overwrite or silent loss.
- Verify persisted registration before source cleanup. Recovery acknowledgement clears only the record, not files. Check manifest, ZIP CRC and executable bits after fresh extraction.
- Native offscreen Qt interaction tests are not a Fedora/KDE or Windows/macOS desktop visual qualification.

---

# gitten 0.2.8 — Scoped corrective QA

- Verify the same case-insensitive profile order in the shared menu and management list; All Repositories remains first; rename reorders while retaining the same active profile and repository.
- Exercise actual Ctrl+Tab and Ctrl+Shift+Tab (including Qt Backtab), forward/backward wrapping and restored per-profile repository sessions, with empty and busy states. Exercise both arrow alternatives across workspace controls without wrapping repository boundaries or hijacking dialog text editing.
- Verify the named-profile manager dropdown exactly, no separate add-registered button, available Add to Profile… with empty inventory and disabled selection-dependent actions. Verify existing named/global registration and remove operations.
- Verify the active repository titlebar during open, close and profile switch; verify exact View order and existing menu/toolbar/shortcut contracts.
- Independently enumerate assigned Qt action bindings and compare with the dialog; search each alternative and reject mixed tokens from different alternatives. Add a synthetic menu and registered window action, confirm both are discovered; change an alternative while open and confirm the displayed/searchable bindings refresh.
- Rerun exact parent and candidate cumulative suites, native offscreen Qt interactions, static release gates, source manifest, ZIP CRC and executable flags on fresh extraction. Fedora/KDE visual qualification is separate from offscreen Qt QA.

---

# gitten 0.2.7 — Profile completion QA

- In All Repositories, verify global inventory, unchanged repository manager actions, global recents and registration-order navigation.
- In a named profile, verify manager search and welcome inventory exclude nonmembers, both recents presentations show member paths only, and Ctrl+Up/Down skips unrelated registrations.
- Add an already registered repository without browsing; register a new folder without opening; open, initialise and locally clone into a named profile. Verify deduplication and membership persistence.
- Remove membership of an active or inactive repository; verify global registration, other memberships and files remain intact. Delete active profile and verify restoration of the independent All session.
- Switch between named profiles and All using actual menu actions, verify per-profile remembered repository restoration, explicit close, empty/unavailable cases, stale UI clearing, busy guard and restart migration from 0.2.6.
- Exercise standard Ctrl+Return and Ctrl+keypad Enter on actual local staged changes. Rerun all inherited tests, check launcher modes and manifest, and repeat checks on freshly extracted source.
- Qualify native Qt interactions offscreen locally; desktop-specific visual appearance, Fedora/KDE/Wayland, AppImage and Windows executable qualification require the target environments.

---

# gitten 0.2.6 — Profiles/display/shortcut QA

- Confirm the exact parent is the supplied manual 0.2.5 source and that its README edits survive except for the 0.2.6 version/features that must be documented.
- Verify Profile persistence, unique profile names, explicit repository membership, active-profile persistence and pruning of registrations that are later removed.
- Verify **All Repositories** is the implicit unfiltered profile; named Profiles filter the start-page registered-Repositories list and Ctrl+Up/Ctrl+Down navigation only. Recent Repositories remains global and unchanged.
- Verify clicking the gitten logo opens the same Profile selector exposed under **Repository → Profile**, including **Manage Profiles…**. Profile membership operations must not open, scan, move, delete, reset or clean repository data.
- Verify Repository menu order keeps Remotes… directly adjacent to Branches…, then a separator, Profile, a separator, Git Author Identity…, Remote Authentication….
- Verify the toolbar left group is Open Repository… then Manage Repositories…; after the expanding spring, the right group is Refresh, Fetch, Pull, Push.
- Verify shortcut mappings exactly: Manage Repositories… = F9; Remotes… = Ctrl+R; Refresh remains F5. Commit Staged registers both Ctrl+Enter and Ctrl+Return and the live Keyboard Shortcuts table displays Ctrl+Enter. Existing plain Enter in the commit-message field remains unchanged.
- Verify Display Font is persisted and applied to Diff/conflict text; Word Wrap persists and switches those review surfaces between NoWrap and WidgetWidth. Default remains NoWrap for users without the new preference.
- Verify titlebar is exactly app name plus version; repository identity remains in the in-window header.
- Run all cumulative tests, static release checks, manifest validation, source ZIP re-extraction and executable-mode checks. Native Qt interaction remains a separate qualification when PyQt6 is unavailable.

---

# gitten 0.2.5 — Repository management and remote workflow QA

- Verify File contains Recent Repositories followed immediately by Manage Repositories…, with no Repositories submenu or registered-repository radio entries.
- Verify Ctrl+Up/Down still walks the registry in registration order, including no-active and end-boundary behaviour, and remains in Keyboard Shortcuts under File.
- Verify Add Remote begins with blank Name and editable `https://github.com/`; Edit Remote retains the selected remote's exact name and URL.
- Verify Pull with no upstream offers Open Branches… and does not launch Pull; selecting it opens the existing Branches dialog. A tracked local branch still runs `pull --ff-only` unchanged.
- Verify Remotes has one button row with Close at far right.
- Verify Manage Repositories has Register Repository… and Manage Repository at left, Open Repository and Close at far right; verify the dropdown's enablement matches the former individual controls.

---

# gitten 0.2.4 — Repository access and presentation QA

- At multiple window heights, verify the start-page identity/actions remain top-aligned and both repository lists expand equally through the remaining vertical space.
- Verify Manage Repositories search filters registered repositories by label or folder path without changing registrations; clear the query and confirm all entries return.
- Verify the five exact shortcut mappings on live actions and in Keyboard Shortcuts, with the superseded Fetch shortcut absent.
- Verify About contains the linked `brunonlinespace` word directly after Bruno Machado, with no separate publisher URL or Configuration line.
- Verify Runtime uses bold field names including colons, normal-weight values and the Configuration label.
- Verify `gitten/requirements.txt` is the only runtime requirements file and both source instructions and AppImage builder use it.

---

# gitten 0.2.3 — Shutdown QA

- Close after repository reads have completed: timers and watcher callbacks stop, worker signal connections are released, and the main window is deleted before `QApplication` cleanup.
- Close while a read-only worker exceeds the five-second drain boundary: the window remains alive, monitoring resumes, and a retry message is shown.
- Confirm active local mutations retain their existing close guard and active network operations retain their existing confirmation/termination path.
- Run the app-close path repeatedly under a native PyQt6 environment; Fedora 44 / KDE Wayland reproduction remains the decisive runtime qualification.

---

# gitten 0.2.2 — Commit Message QA

- Verify Commit Message follows the separator after Unstage All and immediately precedes the commit action.
- Verify exclusive Ask every time and Custom… selection, saved preference restoration, cancellation and preservation of in-progress edits.
- Verify the editable field is pre-filled after opening a repository and after a successful commit. No commit occurs from selecting a preference.

---

# gitten 0.2.1 — Visit Online QA

- Verify header link directly follows repository name on one row; local path remains below.
- Verify URL conversion, origin priority, unique fallback, credential-free browser URLs and rejection of local/unsupported/malformed destinations.
- Verify link visibility and tooltip update through repository switches, remote edits/removal, Refresh and close; clicking must re-resolve the active configuration and never open a previous repository.
- Verify actual link activation and browser URL routing without contacting remotes.
- Run cumulative tests and release gates; native PyQt6/Fedora remains a distinct runtime qualification.

---

# gitten 0.2.0 — Help menu parity QA

- Assert exact Help order, names and separators; Documentation F1 and Git Terminology Shift+F1 must be unique QAction shortcuts.
- Verify documentation resolves the canonical local README in portable source, frozen data, executable-adjacent and AppImage documentation layouts; missing or failed open is reported without a website fallback.
- Verify GitHub Repository and Raise an Issue target the canonical repository and its new-issue page.
- Verify the unchanged live shortcuts table picks up F1 and Shift+F1 and retains all prior assignments.
- Verify exact README inclusion in the frozen spec and existing AppImage staging, correct build version, cumulative tests and manifest.

---

# gitten 0.1.9 — action corrective QA

- Confirm Help contains Runtime but no standalone Git Version action; the existing Runtime Git Version probe and refresh remain unchanged.
- Verify the remapped native QActions and their original callbacks; ensure neither shortcut has another assignment.
- Verify the unchanged dynamic Keyboard Shortcuts dialog discovers both new assignments.
- Compare all runtime/UI code against exact 0.1.8 and run cumulative release gates.

---

# gitten 0.1.8 — keyboard crash QA

- Verify no application-wide event filter or GittenWindow.eventFilter override remains.
- Verify generic ShortcutOverride events and real QKeyEvents return explicit booleans without exceptions; check disabled actions and deleted-wrapper fallback.
- Verify Ctrl+Up/Down in Diff, Changes, History, commit field and start lists; unrelated shortcuts and modeless dialog input retain native behaviour.
- Verify registration-order, stopping boundaries, busy guard, no-active handling and existing action catalogue remain unchanged.
- Run cumulative gates, including native PyQt6 tests on an available Qt6 environment. Fedora 44 / KDE Wayland reproduction is a separate runtime qualification gate.

---

# gitten 0.1.7 — QA

- Inspect explicit Runtime Git Version and refresh on re-request.
- Inspect adjacent repository keyboard navigation, registration-order boundaries, no-active selection, busy guard, active radio state.
- Inspect the Nuxpad 2.4.0 modeless shortcut table, live action catalog, fuzzy shortcut matching, category filter and dialog lifetime.
- Inspect the single Branches button row and independent upstream option enablement. Preserve all branch operation logic.
- All cumulative gates remain mandatory; real Qt visual checks require PyQt6.

---

# gitten 0.1.6 — QA

- Genuine uninitialised folder: display Git diagnostic and explicit Yes/No offer; No leaves files and metadata untouched; Yes creates main, without staging or committing.
- Existing repository, nested paths, broken Git metadata, missing paths and quiet startup retain safe handling; relinking does not initialise.
- Register after confirming initialisation without opening the repository; Open after confirming initialisation activates and remembers it.
- Exclusive radio menu selection, failed switch restores active state, close clears selection.
- File menu Exit and separator, Ctrl+R Manage Repositories, logo-only workspace branding.
- All cumulative release gates remain mandatory.

---

# gitten 0.1.5 — QA

- Verify both direct registration and automatic registration on Open, Clone and Initialise, including deduplication, persistence and independent Recents.
- Verify repository switching clears all old repository-specific state before async refresh, including History diff; stale results and errors must be ignored.
- Verify File action order, right-aligned remote toolbar group, and title in native window manager.
- Verify new repositories initialise to main without changing existing repository branches.
- Run all cumulative backend, packaging, manifest and UI tests; report native tests not executed separately.

---

# gitten 0.1.4 — QA

0.1.4 is a UI/workflow release derived directly from exact accepted 0.1.2. Rejected 0.1.3 release-publishing code must be absent.

## Release gates

- `python3 -S main.py --version` reports exactly `gitten 0.1.4` without importing Qt or writing preferences.
- All cumulative backend, GitHub authentication, Suite-package, manifest, identity, archive-cleanliness and executable-mode tests remain mandatory.
- Main workspace has permanent **Changes**, **Diff**, **History** panes and no Changes/History `QTabWidget`.
- Recent Repositories and registered Repositories are separate persisted concepts.
- Registered Repository removal never deletes/moves/cleans/resets repository data.
- Inactive registered Repository folders are not scanned or watched.
- Repository toolbar contains no separator and includes explicit spacing.
- Titlebar includes `0.1.4`.
- About and Keyboard Shortcuts match the Nuxpad presentation conventions adapted to truthful gitten content.
- 0.1.2 Branches and Remote Authentication layouts remain retained.

## Native qualification boundary

Static/source QA does not substitute for visual Qt runtime qualification. If PyQt6/native AppImage/Windows/Flatpak environments are unavailable, those visual/runtime checks must be reported as unexecuted.
