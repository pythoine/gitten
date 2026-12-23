# gitten 0.3.0 — Alphabetical ordering scope audit

Exact parent: user-supplied `gitten-0.2.9-readme.zip`, SHA-256 `922a4d3fdc53cdcdb01ab2448bfe3681f67490f8ddc34c626c2b844cfd7326c9`.

RepositoryRegistry.ordered_repositories() supplies one case-folded name/stable-ID projection; raw repositories and serialise() retain insertion order. ProfileRegistry.scoped_repositories() now traverses that projection, preserving its membership predicate. This covers Manage Repositories, the welcome screen and navigation through the existing _profile_repositories route. Two direct presentation loops in app.py (Add to Profile and Manage Profiles) now use the same method. No other app.py methods change. Profile selector order, recent-history chronology, storage shape and relocation remain unchanged. Equal case-folded names deterministically tie-break by stable repository ID, without using filesystem paths as the primary ordering.

Root README is byte-identical to the supplied corrected copy after replacing its single Current release version. Only approved ordering, associated tests, version metadata, internal release documentation and manifest change.

---

# gitten 0.2.9 — Relocation-only scope audit

Direct parent SHA-256: `74937376e839e62855e5f869433b801e3db3510705cd2e09818143dfeb3d69e8`.

The new repository_relocation.py owns preflight, exclusive filesystem operations, cross-device data and metadata verification, rollback and recovery-record handling. app.py integrates it into the existing manager and session lifecycle; existing registry relink updates the stable record rather than creating a new identity. The worker runs outside the GUI thread. The persisted registration is checked before cross-device source cleanup. Existing Git backend, registry/profile model, authentication, theme, shortcuts, main UI construction and commit layout are unchanged. No migration of the repository registry format is needed.

Recovery is deliberately non-destructive: uncertain copies and their recovery record remain for inspection. No attempt is made to rewrite externally dependent Git configuration, relative remote URLs, linked worktrees or other external references. Other writers must be closed; concurrent arbitrary filesystem modifications cannot be fully excluded. Cross-platform exclusive rename support is required, otherwise relocation fails safely. Native visual qualification is separate from offscreen Qt checks.

---

# gitten 0.2.8 — Surgical scope audit

Direct parent SHA-256: `f557badfefacc05a6a904405672893e3e73e16a9d0f758be93522daf587772d0` (gitten-0.2.7-source.zip).

Only app.py and the ProfileRegistry presentation helper change at runtime, apart from version metadata. The existing global register and profile storage remain unchanged. Sorted profiles are an ordered projection of existing records; cycling follows that projection with All Repositories first. The existing session selector, restore, reset and Git operations are reused unchanged. Arrow alternatives and profile Tab actions use native QAction dispatch through the existing workspace-local ShortcutOverride guard. No global event filter is added; unrelated dialog text navigation remains native.

The repository manager keeps its existing row and registration behaviour; the one new dropdown action invokes the existing Add Registered operation under the agreed wording. The named-profile manager button stays enabled with no selection; selection-dependent actions remain disabled. The global manager retains its prior actions and selection guards.

The titlebar restores the active GitRepository name before the existing app/version identity. View is reordered only. The shortcut inventory queries action.shortcuts(), rather than action.shortcut(), and discovers registered window actions through action-owned category metadata rather than separately listing command names or key sequences. It displays a single row per action, with all assigned alternatives separated by a slash and independently searchable. QAction.changed updates known assignments in the open dialog via a dialog-owned timer; newly registered actions are rediscovered whenever the dialog is opened or invoked again.

The Git backend, GitHub authentication, runtime paths, remote-web routing, repository storage, theme assets, logo, toolbar, branch/remotes/auth dialogs, packaging shape and existing functionality are preserved. The public README is edited only to reflect the agreed corrections. Changes to older release-check assertions reverse only the specifically superseded primary-only shortcut and titlebar requirements.

---

# gitten 0.2.7 — Surgical profile completion audit

Parent: `gitten-0.2.6-source.zip`, SHA-256 `bfee32a1a809b6c102cc8419514f880ce551cfbddb78fb1ef7197a72328e73ac`. Manual README ancestor: `gitten-0.2.5-manual.zip`, SHA-256 `3e31652c112e8623149cc5e9aec4d1373665b9f27f890111c7788cd53eb63638`.

The old profile filter covered the welcome register and navigation but not Manage Repositories, recents, activation or restoration. One membership predicate now defines each named profile's membership across these routes. The global registry remains authoritative for repository IDs, labels and folder pointers; neither duplicate registrations nor independent Git state are introduced. Profile registry schema 2 adds a map of last repository IDs keyed by profile ID (empty string denotes All Repositories), without changing the existing membership serialization. The 0.2.6 last path seeds All and seeds the selected named profile only when the existing registration is a member. Legacy configurations without a register still use the prior quiet startup path in All. Global removal prunes stale profile memberships and remembered IDs.

Profile selection is blocked while local mutations or network operations are active. Session restoration uses the existing reset, exact-root validation and activation paths; the prior repository's async reads and watchers cannot continue updating a different repository. Removing membership does not unregister or touch files, and shared label/relink changes remain global by design. The shared path-based recent history is filtered rather than duplicated; clearing scoped entries also removes those entries from All and any other profile sharing them.

Runtime code changes are restricted to the profile-related manager/dialog, preference persistence, repository activation/session transitions, recents and profile enablement in `app.py`, and the profile model in `repository_registry.py`. The underlying `RepositoryRegistry` class, Git backend, authentication, remote web routing, runtime paths, themes, assets, existing remote/branch/auth dialogs and toolbar/shortcut definitions remain unchanged. The manually edited README is preserved with only the new release number and profile-specific descriptions changed from 0.2.6.

---

# gitten 0.2.6 — surgical profile/display/shortcut audit

Direct parent SHA-256: `3e31652c112e8623149cc5e9aec4d1373665b9f27f890111c7788cd53eb63638` (`gitten-0.2.5-manual.zip`).

This release extends the existing non-Git `RepositoryRegistry` model with a separate `ProfileRegistry` containing only profile identity, display name and registered-repository IDs. Profile selection changes which already-registered records are presented/navigated; it does not instantiate `GitRepository` for inactive records and does not add filesystem or Git operations.

The toolbar and Repository menu changes are QAction placement only. Refresh retains F5. Manage Repositories moves from Ctrl+R to F9; Remotes takes Ctrl+R. Commit keeps its existing callback and adds the second Qt key sequence needed for the ordinary Return key, alongside keypad Enter.

Display Font and Word Wrap are application preferences only. The existing fixed-font/no-wrap presentation remains the default when no saved preference exists. Conflict text views consume the same display preferences but retain their existing read-only and Git semantics.

The titlebar is reduced to application name/version as previously requested; current repository identity remains visible in the existing workspace header.

Frozen backend hashes from the supplied parent:

- `gitten/git_backend.py`: `8dafd549598845aed313a037ea8f31ed6995975e98a7ad477b09765eb1594628`
- `gitten/github_auth.py`: `f7e3a821ee18c8105dedd9aebbc69cc77cc0d912cbdfdb31fc943c45b8e66c8b`

No Git command semantics, remote-authentication logic, themes or artwork are changed.

---

# gitten 0.2.5 — scoped repository and remote workflow audit

Direct parent SHA-256: `ea4abe5aa592530c13ffca062476814c257576693b59b46c4974b9b19476c02c`.

The removed File submenu was a presentation projection of `RepositoryRegistry`; Ctrl+Up/Down already reads that registry directly and continues to do so. Registry persistence, order and start-page inventory remain unchanged.

Pull adds only an upstream preflight and an Open Branches… route. Tracked pulls retain the exact existing `pull --ff-only` invocation. Add Remote changes only its initial editable field values. The Remotes and Manage Repositories changes recompose existing controls onto single rows and, in the latter, move the existing three management callbacks into a dropdown with their original selection guards.

Git backend, authentication, repository data, shutdown, shortcuts, themes and artwork remain unchanged.

---

# gitten 0.2.4 — scoped repository presentation audit

Direct parent SHA-256: `bc1423e3ddc15a4f5c20990eca67c2fe953b531b98040678deacf61f23aa7681`.

The start-page change removes only its leading and trailing stretch items; the existing repository inventory layout retains stretch factor 1 and therefore receives the remaining height. Manage Repositories filtering is read-only and matches the existing label and folder-path projections.

Only the five authorised QAction shortcut values change. About and Runtime alter only the requested labels, link placement and font weight. The runtime dependency file is relocated byte-identically into `gitten/`, with source, build, tests and manifest references changed accordingly.

Git backend, authentication, registry persistence, shutdown lifecycle, existing commands, menu structure, themes and artwork remain unchanged.

---

# gitten 0.2.3 — orderly shutdown audit

Direct parent SHA-256: `dd1c11344b9f1e30501d0bf9cb8addc314dd8b20bc872571df931fa6b499b20e`.

The supplied Fedora 44 coredump identifies a SIGSEGV in SIP/PyQt6 while `QApplication` is releasing wrappers after the main event loop has returned. The exact offending wrapper is not identified. This correction explicitly quiesces gitten-owned timers, watcher callbacks and read workers while their receivers remain valid, then deletes the main window and its child object tree before releasing `QApplication`.

If a read worker cannot drain within five seconds, shutdown is refused without deleting the live Qt object tree. Existing local-mutation and network-operation close guards remain in force. No Git command semantics, action mapping, menus, themes or artwork are changed. Native Fedora 44 / KDE Wayland reproduction is still required to prove closure of the reported environment-specific crash.

---

# gitten 0.2.2 — Commit Message audit

Direct parent SHA-256: `edc3f729b0b3ffe016c1083000789fb5e022e00e9350291ceaeeb54d562d41ad`.

The new submenu uses the existing separator. The default is stored globally in gitten preferences, and the commit field remains editable. An existing in-progress message is preserved when changing the default. Cancelling the custom dialog restores the previous selection. The opening README Publisher line was removed, and the footer credit is retained.

---

# gitten 0.2.1 — scoped Visit Online audit

Direct parent SHA-256: `ea3c0c8e712d7c81d002659086119151705f926bdf7d3bef0306d8e87ecec9b3`.

The main-window repository identity row now includes the local hyperlink signal, repository state reuses its existing local remote list, and session reset clears the link. On activation, the current repository configuration is re-read before QDesktopServices is invoked. A pure remote-web helper and tests were added separately; Git backend, authentication, registry, networking, configuration, prior dialogs and all theme resources are unchanged. No remote validation network request is made.

---

# gitten 0.2.0 — Help menu parity audit

Direct parent SHA-256: `0e01b84faf98a0232f278224dc254fe188a405cde54d0d889ed2a14167484709`.

Only the Help action/menu builders and added documentation opener differ in application methods. RuntimePaths receives a documentation-only path resolver. All prior workflow, Git backend, dialog implementations, themes and artwork are byte-identical; the frozen build specification adds the root README data file, and the AppImage builder version is updated from its pre-existing stale 0.0.7 value to 0.2.0 solely for release identity consistency.

---

# gitten 0.1.9 — strictly scoped action corrective

Direct parent SHA-256: `22195c9b777772bda4eac92fbb7eb6493f63cf46e23465dbdcf03963b110c7b6`.

Only the two QAction shortcut assignments and removal of the redundant Git Version action/menu entry and its now-unused display slot change. The Git Version probe, Runtime dialog, dynamic shortcut catalogue and Keyboard Shortcuts implementation are byte-identical. README reflects only the requested action changes and version. All other application logic, preferences, resources and backend remain unchanged.

---

# gitten 0.1.8 — targeted keyboard crash corrective

Direct parent SHA-256: `4546045c1d7e0ff2d6980dede9f7065214bbd210a84036e3aaf3c682d9994368`.

The supplied Fedora 44 ABRT stack identifies PyQt6 exception reporting within a QMainWindow application-event-filter callback during key/shortcut dispatch. It does not include the Python exception text. The 0.1.7 global filter accessed key-specific methods based only on the event type, without checking its Python wrapper. Remove that global callback entirely, replace it with a local QObject filter that checks QKeyEvent before reading key properties, and preserve native QAction dispatch. The exact Fedora failure is not reproduced here; the new guard also handles generic events and deleted-object RuntimeError without propagating an exception through the callback.

All repository/Git, auth, configuration, runtime paths, existing dialog behaviour, themes and artwork remain source-identical apart from the localized UI correction and release/test bookkeeping.

---

# gitten 0.1.7 — strictly scoped source audit

Direct parent SHA-256: `745e1e31d7401c6cf19789df9ba2018171b1d6e5b35e746e19966ea270acf082`.
Nuxpad 2.4.0 reference SHA-256: `54f637ffaaacb439bcec1d7565bc06175bd6668969e769572088a7e1343fbc5f`.

The Git backend, GitHub authentication, registry model, runtime paths, existing theme stylesheets, and artwork remain byte-identical. Only requested application UI, two transplanted dialog-only QSS resources, version metadata, documentation and regression tests are changed.

---

# gitten 0.1.6 — targeted corrective source audit

Direct parent SHA-256: `702ac0253e95d2eeddff2c28af9ae7201ba68fe390f54801926fc39eeb3319d3`.

The Git backend change distinguishes confirmed not-a-repository errors from other discovery failures. A shared, confirmation-gated resolver is used by Open and Register. Existing Git metadata, other Git errors, quiet startup and registration relinking do not trigger the offer. Other Git commands, network/authentication logic, registry model, artwork, and styling remain unchanged.

---

# gitten 0.1.5 — corrective source audit

Parent SHA-256: `25b4400d2768764022dd3b7f5d9d35588d4eacf394813099bc03d63fb78d71a0`.

Registry dialog discovery mistakenly returned the Path.root filesystem-anchor string instead of the discovered repository Path. The subsequent folder.name access can raise AttributeError. The supplied ABRT stack contains PyQt's exception printer, a clicked button, and a nested action/dialog activation; the source defect is a strong match. The log does not identify the exact Python exception, so Fedora reproduction remains necessary.

---

# gitten 0.1.4 — source and UI audit

## Parent

Canonical parent: **gitten 0.1.2**.

**gitten 0.1.3 is a rejected source and is not incorporated.** Its version identifier remains consumed for traceability.

## Scope

0.1.4 changes application presentation, shortcuts, preference metadata for the registered Repository inventory, documentation and QA. It adds `gitten/repository_registry.py` as a lightweight path/label registry only; it does not operate on Git data.

The accepted 0.1.2 Branches and Remote Authentication dialog presentations are retained. Existing Git backend and GitHub authentication semantics remain frozen.

## Destructive-boundary audit

- Close Repository remains session-only.
- Removing a Repository registration removes only the configuration record.
- Relink changes only the registered folder pointer.
- No registration operation invokes Git mutation, filesystem delete/move, `git reset`, or `git clean`.
