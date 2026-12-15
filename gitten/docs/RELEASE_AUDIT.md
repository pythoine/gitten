# gitten 0.1.0 — Complete GUI MVP audit

## Scope

0.1.0 closes the blocking routine-workflow gap identified by live Push testing: GitHub remote authentication can be completed from gitten without command-line intervention. Version/documentation/QA/manifest bookkeeping is included.

## Frozen / excluded

- Official logo and application-owned Dark/Light/System resources are not redesigned.
- Clone/remotes/branch/upstream, Changes/hunks, conflict and history/recovery behaviour remain cumulative.
- Pull remains `--ff-only`; force push remains absent.
- No mounted-drive/GitHub Drive work.
- No interactive rebase, stash manager, submodules/worktrees or GitHub Issues/PR/Actions integration.

## Security decisions

- Git author identity remains system `git config` and is explicitly separate from remote authentication.
- gitten does not accept or persist GitHub passwords, PATs or private keys.
- GitHub CLI owns browser OAuth and its credential storage; gitten calls `gh` directly without a shell.
- Successful browser sign-in is followed by GitHub CLI's `auth setup-git` for the selected host.
- Displayed authentication process output is sanitised to hide token lines.
- Failed Push/Pull/Fetch does not change local commits or working files; the GUI states this before offering authentication.
