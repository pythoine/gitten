# gitten 0.1.0 — Complete GUI MVP

0.1.0 advances from exact issued gitten 0.0.9. It closes the blocking MVP gap exposed by real Push testing: remote authentication can now be managed graphically without opening a terminal.

## Graphical remote authentication

- Adds **Repository → Remote Authentication…** for configured remotes.
- GitHub HTTPS/SSH remotes are recognised from their remote URL.
- **Sign in with Browser** runs GitHub CLI directly through `QProcess`; no shell window is exposed.
- Browser login uses GitHub CLI's web flow, then gitten runs GitHub CLI's Git credential-helper setup for that host.
- **Check Status** and **Sign Out…** are available graphically.
- Clone exposes **Authenticate GitHub…** before cloning a private GitHub repository.
- Common Fetch/Pull/Push/Clone authentication failures offer the graphical authentication workflow rather than dumping the user into a terminal.
- After a successful repository-operation authentication, gitten can retry the failed network action.

## Security boundary

- gitten never asks for, reads, logs or stores a GitHub password, personal access token or SSH private key.
- Authentication secrets remain owned by GitHub CLI / its credential storage and the normal Git credential-helper chain.
- Authentication activity shown in the dialog is sanitised; token lines are hidden.
- The Git author name/email dialog is renamed **Git Author Identity…** and explicitly distinguishes commit authorship from remote authentication.

## Runtime and UX

- Runtime reports GitHub CLI availability and executable path.
- Existing local commits are explicitly described as safe when a remote network operation fails authentication.
- GitHub authentication remains provider-specific; non-GitHub remotes continue using their existing Git credential mechanisms without invented provider behaviour.

## MVP boundary

0.1.0 completes the supported everyday GUI lifecycle: clone/init, remotes, author identity, remote authentication for GitHub, changes/hunks, commit, branches/upstreams, Fetch/Pull/Push, conflict handling, history restore/revert and multi-select. Advanced rebase/stash/submodules/worktrees and provider collaboration APIs remain outside MVP.
