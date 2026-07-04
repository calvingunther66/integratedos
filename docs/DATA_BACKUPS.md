# Data Backups: full-data backups with restic (M)

Where the **Backups** module snapshots the small, hand-restorable state (the
database + config + app definitions), **Data Backups** backs up your bulk data
trees — user files, app volumes, whole directories — using
[restic](https://restic.net): encrypted, deduplicated, browsable snapshots to
local disk, an attached NAS, or a cloud/rclone remote. Requires the
`datavault.manage` permission.

## Setup

1. **Install restic** — `deploy/install.sh` installs it; or `sudo apt install
   restic`.
2. **Set a repository password** — restic encrypts everything with a password.
   The installer writes a random one to
   `INTEGRATEDOS_RESTIC_PASSWORD_FILE` (default
   `/var/lib/integratedos/restic.pass`, mode 600). **Keep a copy** — without it
   your backups cannot be restored.
3. **Configure** — Data Backups → **Edit config**:
   - **Repository** — where snapshots live. Examples:
     - `/mnt/nas/restic` (local disk / mounted NAS)
     - `sftp:user@host:/backups/restic`
     - `s3:s3.amazonaws.com/bucket/path`
     - `rclone:remote:path` (any of rclone's 70+ backends)
   - **Paths** — one directory per line to back up (e.g.
     `/srv/integratedos/files`).
   - **Schedule** — a cron expression + whether it's enabled.
   - **Retention** — keep-last and keep-daily counts for pruning.
4. **Init repo** — one-time; creates the encrypted repository.
5. **Back up now** — runs a snapshot (streamed in the job console). After the
   first, the schedule (and the Automations `data_backup` action) will run it.

## Restore

The **Snapshots** table lists every snapshot (id, time, paths). **Restore** a
snapshot into a target directory — restore to an empty dir and copy back rather
than overwriting live data. **Prune old snapshots** applies your retention policy
(`restic forget --prune`).

## Notes

- The repository password file is a **secret** — anyone with it and the repo can
  read your data. It's stored server-side and never sent to the browser.
- restic deduplicates across snapshots, so daily backups of large trees stay
  small after the first.
- Off a Pi (dev/testing) a **mock** driver keeps an in-memory repo so the whole
  init → backup → snapshots → restore → prune flow works without restic.
- Pair with **Automations**: a `disk > 90%` metric rule with a `data_backup`
  action snapshots before you run low on space.
