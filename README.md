<p align="center">
  <a href="https://github.com/pythoine/gitten">
    <img
      src="gitten/assets/icons/gitten.png"
      alt="gitten"
      width="256"
    >
  </a>
</p>

# gitten

**Friendly. Fast. Focused.**

gitten is a lightweight standalone desktop Git client built with Python and PyQt6. It provides a focused graphical workflow for repositories, changes, commits, branches, remotes, conflicts, history, and GitHub authentication while continuing to use the host system Git implementation underneath.

Current release: **0.2.9**

Repository: <https://github.com/pythoine/gitten>

## What gitten is

gitten is designed for people who want the everyday Git workflow available through a direct desktop interface without replacing Git itself with a second implementation.

Repositories remain ordinary Git repositories on disk. gitten opens, initializes, or clones them, reads their real Git state, and delegates repository operations to the system `git` executable. It does not introduce a private repository format or copy source files into an application database.

The normal supported workflow can be completed graphically: inspect changes, stage files or individual textual hunks, commit, manage remotes and branches, Fetch, Pull, Push, inspect conflicts and history, restore earlier file contents, and authenticate an HTTPS GitHub remote through GitHub CLI when that integration is available.

<p align="center">
  <img src="https://raw.githubusercontent.com/pythoine/.github/main/screenshots/gitten/screenshot-gitten-launcher.png" alt="Launcher" width="400"/>
  <img src="https://raw.githubusercontent.com/pythoine/.github/main/screenshots/gitten/screenshot-gitten-repository.png" alt="Repository" width="400"/>
</p>

## Highlights

- Open an existing Git repository, **initialize** a local repository, or **clone** into a chosen destination.
- Recent-repository history with direct reopening.
- A separate persistent **Repositories** register for named, curated repository folders, adapted from the Desk applications.
- Repository remotes with **Fetch URL / Push URL** inspection plus Add, Edit, and Remove controls.
- **Staged, Changes, Untracked, and Conflicts** working-tree groups.
- Multi-select Stage, Unstage, and confirmation-gated eligible Discard operations.
- Palette-aware textual diff view with **individual hunk navigation**.
- Stage or unstage an individual textual hunk without rewriting the working file.
- Automatic debounced working-tree monitoring plus manual **Refresh**.
- Commit staged changes with graphical **Git Author Identity** management for repository or global name/email configuration.
- Local and remote-tracking branch inspection with upstream and ahead/behind state.
- Create, switch, rename, and safely delete local branches.
- Explicit first-push workflow for publishing a branch and setting its upstream.
- Conservative **Pull using `--ff-only`** and ordinary non-force Push.
- Graphical GitHub HTTPS authentication through **GitHub CLI** with browser sign-in, status, sign-out, and Git credential-helper setup.
- Conflict inspection with Base / Ours / Theirs views, resolved-file staging, and supported Continue / Abort actions.
- Commit history with changed-file inspection, historical file viewing, **Restore File**, and confirmation-gated **Revert Commit**.
- Application-owned **Dark, Light, and System** themes.
- Searchable **Git Terminology** reference, Keyboard Shortcuts, Runtime diagnostics, Git version information, GitHub and project information.
- No embedded Git library and no Gitten-owned password, token, or private-key store.

## Interface

gitten keeps its command structure compact:

**File · Repository · Changes · View · Help**

The main window combines repository status, branch selection, working changes, diff/review information, history, and the commit controls in one workspace. The working area uses three permanent horizontal panes — **Changes · Diff · History** — rather than hiding Changes and History behind tabs. The fixed Repository toolbar keeps **Open Repository** and **Manage Repositories** at the left, while **Refresh, Fetch, Pull, and Push** occupy the right-hand side.

The titlebar shows the active repository name followed by gitten and its version; when no repository is open it shows only the application name and version. The repository name is followed by **Visit Online…** when an unambiguous browser-compatible remote is available. It prefers `origin`, opens the current repository’s web page, and is hidden for local-only or ambiguous remote configurations.

### File

File provides:

- **Initialise Repository…** — creates new repositories with the initial branch named `main`.
- **Open Repository…**
- **Clone Repository…**
- **Close Repository**
- **Recent Repositories**
- **Repositories**
- **Open Repository Folder**
- **Refresh**
- **Exit**

Opening a file path inside an existing repository resolves that repository rather than treating the file itself as a repository. If Open Repository or Register Repository selects a plain, uninitialised folder, gitten displays the Git diagnostic and offers to initialise it; nothing is initialised unless you confirm. **Recent Repositories** is an automatic history of repositories you opened. **Repositories** is a separate persistent register. Opening, cloning or initialising a repository automatically registers it; use **File → Manage Repositories… → Register Repository…** to register a folder without opening it. The manager saves each change immediately, and can also rename its display label, relink a moved folder, remove only the registration, or open a registered repository. Ctrl+Up or Ctrl+Left and Ctrl+Down or Ctrl+Right navigate the persistent register directly. Removing a registration never deletes the repository folder, Git history, or files. **Close Repository** closes only the current gitten session and returns to the start screen; it does not delete, move, or alter the repository.

**Relocate Folder…** in **Manage Repositories → Manage Repository** physically moves the selected repository, unlike **Relink Folder…**, which only changes its registered path. Choose an existing destination parent folder; gitten retains the repository folder's name and asks for confirmation. The entire directory, including Git metadata and uncommitted files, is moved without overwriting an existing destination. The registration, label, profile memberships, remembered sessions and recent entry follow the moved repository; if it was open, gitten reopens it and preserves the draft commit message. Different-filesystem moves verify the copy before removing the original. Close other gitten instances and programs that could modify the repository before moving it. Complex or externally dependent layouts (including linked worktrees and nested repositories) are refused rather than risk damage. If an interruption leaves a recovery record, inspect the listed folders before clearing it; clearing the record does not delete files. Use Relink Folder… if manual recovery is needed.

### Repository

Repository provides the network and repository-configuration controls:

- **Fetch**
- **Pull**
- **Push**
- **Remotes…**
- **Branches…**
- **Profile**
- **Git Author Identity…**
- **Remote Authentication…**

Remote and branch configuration is performed through Git commands rather than by directly rewriting `.git/config`. **Profile** selects either **All Repositories** or a named persistent set of registered repositories; **Manage Profiles…** creates, renames, removes, and assigns repository membership. The same selector is available by clicking the gitten logo. All Repositories is always first, followed by named profiles in alphabetical order; Ctrl+Tab and Ctrl+Shift+Tab cycle forward and backward through that order, wrapping at the ends. Named profiles filter Manage Repositories, the welcome-screen register, Recent Repositories and repository navigation; All Repositories shows the global inventory and recent history. Registering, opening, cloning or initialising a repository in a named profile adds it to that profile as well as the global register. In Manage Repositories → Manage Repository, **Add to Profile…** adds an existing registration without browsing for its folder; **Remove from Profile** leaves its global registration and other memberships intact. Each profile remembers its own last open repository, including All Repositories. Switching restores that repository if available, or returns to the welcome screen; explicitly closing a repository clears only that profile's remembered session. Clearing recent history in a named profile removes its visible entries from the shared recent history. Profile membership never deletes or modifies repository files.

### Changes

Changes mirrors the active working-tree selection:

- **Stage**
- **Unstage**
- **Discard…**
- **Resolve Conflict…**
- **Stage Hunk**
- **Unstage Hunk**
- **Stage All**
- **Unstage All**
- **Commit Staged**

The Changes tree supports multi-selection. Whole-file actions can therefore be applied to several eligible paths together, while hunk operations remain deliberately tied to one textual diff/hunk at a time.

### View

**View → Theme** provides:

- Dark
- Light
- System

Themes are application-owned and are available independently of packaging format. **View → Display Font…** customises the font used by textual Diff/conflict review surfaces, while **View → Word Wrap** toggles line wrapping without changing repository contents. View also provides **Focus Changes**, **Focus Diff**, and **Focus History** for direct keyboard navigation between the three permanent panes.

### Help

Help provides:

- **Documentation** — opens the local root README.md.
- **Git Terminology…**
- **Keyboard Shortcuts**
- **GitHub Repository**
- **Raise an Issue**
- **Runtime…** (includes Git Version)
- **About gitten**

Git Terminology is a retained, searchable reference that explains Git terms in plain language and relates them to the corresponding gitten workflow.

## Changes and staging

The **Changes → Commit Message** submenu offers **Ask every time** and **Custom…**. A custom default is saved in gitten preferences and pre-fills the editable commit message field when a repository is opened and after each successful commit. Choosing Ask every time clears the saved default. Commits always require an explicit action.

gitten reads the working tree into four practical groups: **Staged**, **Changes**, **Untracked**, and **Conflicts**.

Selecting one changed path shows the applicable textual diff. Multiple paths can be selected together for whole-file Stage, Unstage, or eligible Discard actions. Destructive discard remains confirmation-gated, and conflicted paths are not passed through the ordinary discard workflow.

Tracked textual modifications can expose individual Git-generated hunks. **Stage Hunk** applies only the selected working-tree hunk to the index; **Unstage Hunk** removes only the selected staged hunk from the index. These operations do not rewrite the working file.

Binary, untracked, conflicted, or otherwise unsuitable changes continue to use whole-file actions rather than pretending that a textual hunk exists.

## Commits and Git author identity

The commit row accepts a commit message and commits the currently staged changes. Pressing Enter while the commit-message field has focus also commits staged changes.

Git requires an author name and email address for commits. **Repository → Git Author Identity…** shows the effective identity and its source, and can configure either:

- the current repository; or
- the global Git user identity.

Repository-local overrides can be removed to return to the global identity. gitten uses `git config` for these operations rather than editing Git configuration files directly.

Author identity is separate from remote authentication: a successful local commit does not automatically publish anything to a remote server.

## Remotes, branches, and upstreams

**Repository → Remotes…** lists configured remotes with their Fetch and Push URLs. Remotes can be added, edited, or removed without assuming that a repository must use a remote named `origin`.

**Repository → Branches…** separates local and remote-tracking branches. Local branches show their upstream and ahead/behind state where available. The Upstream… button offers Set Upstream… and Remove Upstream in one menu.

The branch workflow supports:

- creating a branch from current HEAD, another local branch, or a remote-tracking branch;
- switching local branches;
- renaming local branches;
- safe local branch deletion using Git's non-force deletion rules;
- setting or removing an upstream;
- publishing a new local branch to a selected remote and setting its upstream explicitly.

Remote-tracking branches are never presented as ordinary local branches or silently checked out into detached HEAD state.

## Fetch, Pull, and Push

Fetch updates the repository's remote-tracking information and refreshes branch/upstream state.

Pull deliberately uses:

```text
git pull --ff-only
```

so gitten does not silently create a merge commit when the local branch cannot be fast-forwarded.

Push uses the configured upstream when one exists. A local branch without an upstream opens the **Publish Branch** workflow so the destination remote and branch remain explicit.

gitten does not expose force-push controls in the current lightweight scope.

## Remote authentication

Git author identity and remote authentication are separate concerns.

For HTTPS remotes hosted on GitHub, **Repository → Remote Authentication…** provides graphical browser authentication when GitHub CLI (`gh`) is available. gitten can:

- identify the selected GitHub remote;
- check GitHub CLI authentication status;
- start browser-based sign-in;
- configure Git to use the authenticated GitHub CLI credential helper;
- show the active account where available;
- sign out through the same graphical workflow.

gitten invokes GitHub CLI directly with argument arrays and does not expose or store the resulting password, token, or private key itself.

Other Git hosts continue to use the host system Git credential mechanisms.

## Conflicts and recovery

Conflicted paths are shown separately from ordinary working-tree changes.

**Resolve Conflict…** can inspect the Git conflict stages where available:

- Base
- Ours
- Theirs
- the current working file

Resolution remains normal Git resolution: edit the working file as required, then **Stage as Resolved**. gitten does not automatically choose or merge conflicting content.

For supported in-progress Git states, the conflict workflow can Continue or confirmation-gated Abort the current merge, cherry-pick, revert, or rebase operation using Git's own commands.

## History

History lists recent commits with their subject, author, and date. Selecting a commit shows its details and changed files.

A historical file can be inspected directly. **Restore File…** restores that file's contents to the working tree without creating a commit automatically. **Revert Commit…** uses Git revert semantics to create a new commit that reverses the selected commit.

Restore and Revert are therefore intentionally different operations; gitten does not use a destructive hard reset as a shortcut for either workflow.

## Appearance

gitten provides application-owned **Dark, Light, and System** themes.

System clears application QSS and follows the active host Qt appearance. Dark and Light use the styles bundled with gitten itself. Theme resources are part of the application source rather than an AppImage-specific wrapper or external theme directory.

The official gitten artwork is the dark roundel with Git branch/node and paw-print motifs, a brown tabby kitten, and the serif `.gitten` wordmark.

## Useful keyboard shortcuts

| Command | Shortcut |
| --- | --- |
| Open Repository… | `Ctrl+O` |
| Clone Repository… | `Ctrl+Shift+D` |
| Open Repository Folder | `Ctrl+Shift+O` |
| Initialise Repository… | `Ctrl+N` |
| Close Repository | `Ctrl+W` |
| Manage Repositories… | `F9` |
| Previous Repository | `Ctrl+Up` or `Ctrl+Left` |
| Next Repository | `Ctrl+Down` or `Ctrl+Right` |
| Previous Profile | `Ctrl+Shift+Tab` |
| Next Profile | `Ctrl+Tab` |
| Refresh | `F5` |
| Fetch | `Ctrl+F` |
| Pull | `Ctrl+Shift+P` |
| Push | `Ctrl+P` |
| Branches… | `Ctrl+B` |
| Remotes… | `Ctrl+R` |
| Stage | `Ctrl+S` |
| Stage All | `Ctrl+Shift+S` |
| Commit Staged | `Ctrl+Enter` or `Ctrl+Return` |
| Focus Changes | `Ctrl+1` |
| Focus Diff | `Ctrl+2` |
| Focus History | `Ctrl+3` |
| Documentation | `F1` |
| Git Terminology… | `Shift+F1` |
| Keyboard Shortcuts | `Ctrl+Shift+/` |
| Exit | `Ctrl+Q` |

Pressing `Enter` while the commit-message field has focus also commits staged changes. Double-clicking a changed file opens it with the desktop default application. **Help → Keyboard Shortcuts** uses the Nuxpad 2.4.0 searchable, modeless table, with a live command inventory and menu filter. Every assigned shortcut, including alternative bindings, is discovered from the registered actions and can be searched.

## Running from source

gitten requires **Python 3**, **PyQt6**, and the host **Git** executable.

Install the declared Python runtime dependency from the extracted source root:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r gitten/requirements.txt
```

Run gitten through the canonical source entry point:

```bash
python main.py
```

A repository or a path inside one can be supplied directly:

```bash
python main.py /path/to/repository
```

The Linux Portable helper can also be used:

```bash
sh gitten/portable/run-gitten.sh
```

To report the application version without importing PyQt6 or starting the GUI:

```bash
python3 -S main.py --version
```

GitHub CLI (`gh`) is optional for ordinary local Git use, but is required for gitten's built-in graphical GitHub browser-authentication workflow.

## Configuration

On Linux, gitten stores its preferences at:

```text
~/.config/brunonlinespace/gitten/gitten.json
```

Preferences include the most recently opened repository, automatic Recent Repositories, the separate named Repositories register, named Profiles, their active selection and independent last-open repository IDs, the selected application theme, Display Font, Word Wrap, and the optional default commit message.

When no current gitten configuration exists, the application can import the former Gitten Pad configuration and then the older Gittypad prototype configuration. Subsequent saves use the current gitten path; the legacy configuration files are not rewritten as part of normal migration.

## Documentation

Technical release, QA, porting, roadmap, and build documentation is retained under `gitten/docs/`.

The source integrity manifest is stored at:

```text
gitten/SOURCE_MANIFEST.sha256
```

## Scope

gitten is a **focused desktop client for everyday Git repository work**. It deliberately uses the host Git executable rather than embedding a second Git implementation.

The current lightweight scope does not provide a graphical commit topology, interactive rebase editor, bisect interface, submodule/worktree management, reflog surgery, force-push controls, provider Issues / Pull Requests / Actions integration, or automatic merge-conflict editing.

These boundaries keep the application centred on routine repository work while leaving Git itself authoritative underneath.

## License

gitten is licensed under the **GNU General Public License v3.0 or later**.

See `LICENSE` for the complete license text.

## Links

- gitten: <https://github.com/pythoine/gitten>
- Issues: <https://github.com/pythoine/gitten/issues>
- Suite Pythoine: <https://github.com/pythoine/suite>
- Publisher: <https://github.com/brunonlinespace/>

Copyright © 2026 Bruno Machado.
