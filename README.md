# gitten

gitten is a small, focused PyQt6 desktop client for everyday Git work.

## Core scope

- Open an existing repository, initialize one, or clone an existing repository into a chosen local destination.
- Inspect, add, edit and remove repository remotes without editing `.git/config` manually.
- Categorized **Staged**, **Changes**, **Untracked**, and **Conflicts** views.
- Palette-aware textual diff preview with individual hunk navigation.
- Multi-select and stage / unstage multiple files at once, or stage / unstage individual textual hunks; stage all / unstage all.
- Confirmation-gated single or multi-selection discard of working-tree or untracked changes.
- Commit staged changes with a message, with graphical Git author identity management when name/email are missing.
- Local and remote-tracking branch inspection with explicit upstream and ahead/behind state.
- Create, switch, rename and safely delete local branches.
- Set/remove upstreams and publish a new branch with an explicit first-push workflow.
- Rich commit history with changed-file inspection, restore-from-history and confirmation-gated revert.
- Inspect conflicts (base / ours / theirs), stage resolved files, and continue/abort supported in-progress Git operations.
- Fetch, pull (`--ff-only`) and push using the system `git` executable.
- Graphical GitHub remote authentication: browser sign-in, status and sign-out through GitHub CLI, with Git credential-helper setup handled from gitten rather than a shell.
- Automatic debounced working-tree monitoring plus manual full Refresh.
- Application-owned Dark, Light and System themes across supported runtimes.
- Recent-repository persistence.
- Portable source launch and generic freezing/AppImage-oriented packaging.

## Help and learning

- **Help → Git Terminology…** opens a retained modeless, floating reference window with search, category filtering and plain-language Git explanations mapped to gitten.
- **Help → Runtime…** reports the live application runtime, Python, PyQt6, Qt, Git and GitHub CLI availability, Python executable, platform and preferences path.
- **About gitten** uses the compact family About layout with the official logo, title/version/description/project information, Built on line, runtime and GPL notice.

## Identity

The product identity is **gitten**. The executable, Python package, desktop entry, AppStream identity, icon names, AppImage layout and preferences path use `gitten`.

The official logo is the approved dark roundel with subtle Git branch/node and paw-print motifs, a refined brown tabby kitten, and a straight serif `.gitten` wordmark. The area outside the roundel is transparent; the artwork uses no shadow, reflection, blur or glow.

## Design boundary

gitten deliberately uses the system Git CLI instead of embedding a second Git implementation. GitHub browser authentication is delegated to GitHub CLI and the normal Git credential-helper chain; gitten never stores passwords or tokens. Advanced interactive rebase, bisect, submodules, reflog surgery and automatic merge-conflict editing remain outside the current lightweight scope.

The source follows the common Pythoine application contract with root `main.py`, `suite-pythoine-component.json`, `README.md`, `LICENSE`, one dependency declaration and the `gitten/` program package. gitten is GPLv3-or-later.

## Requirements

- Python 3
- PyQt6 6.6+
- Git available on `PATH`
- GitHub CLI (`gh`) available on `PATH` for GitHub browser authentication managed through gitten

Run:

```bash
python3 main.py
python3 main.py /path/to/repository
```

Preferences on Linux are stored at `~/.config/brunonlinespace/gitten/gitten.json`.
When that file does not yet exist, gitten can read the former `gitten-pad/gitten-pad.json` preference file, then the older `gittypad/gittypad.json` prototype file; subsequent saves use the new gitten path.

## Release

Current release: **0.1.0**
