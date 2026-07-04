# Dev Studio: edit, test, and ship IntegratedOS from the device

Dev Studio lets you (and Claude Code) modify IntegratedOS **on the Pi**, run its
tests, and push to git — all from the browser. It works in a separate
**workspace clone** so nothing you try affects the running service until you
deliberately update.

```
/opt/integratedos                     ← the LIVE deployment (what's running)
/var/lib/integratedos/workspace       ← the Dev Studio workspace (edit here)
```

## Setup (once)

1. Open **Dev Studio** → **Set up workspace**. This clones the repo's `origin`
   into the workspace directory (streamed live).
2. **Install deps** builds the workspace's Python venv so tests can run.
3. If you'll use the Claude Code terminal, authenticate the CLI once on the
   device as the service user:
   ```bash
   sudo -u integratedos claude login
   ```

## The workflow

- **Editor** tab — browse the workspace file tree and edit any text file in the
  browser; **Save** writes it to the workspace (path-sandboxed to the workspace
  root).
- **Workspace Terminal** tab — a real shell rooted in the workspace, or switch
  to **Claude Code** mode to run the `claude` CLI there. Ask Claude to make a
  change and run the tests; it operates only inside the workspace clone.
- **Run tests** / **Build frontend** — execute `pytest` and the Vite build as
  streaming jobs; watch output live and confirm green before shipping.
- **Commit & push** — enter a message and push to the repo. Commits are
  attributed to your IntegratedOS user.

Once your change is pushed and merged, apply it to the live service from the
**System Update** page (**Update now**), which pulls, rebuilds, and restarts.

## Why a separate workspace?

- The live service keeps running while you experiment — a broken edit or a
  failing test never takes the site down.
- Tests run against the workspace's own venv, isolated from the deployed one.
- You explicitly promote changes (push → System Update), so there's always a
  clean git history and a deliberate deploy step.

## Permissions & safety

- Dev Studio requires the **`dev.use`** permission. Treat it like SSH access: a
  user who can push code and run a device shell can do anything the service user
  can. Grant it only to trusted admins and enable 2FA for them.
- Every edit, commit, push, and terminal session is written to the audit log.
- Git operations use the workspace's configured remote and credentials; store a
  deploy key or token for the service user if pushing to a private repo.
