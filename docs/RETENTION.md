# Scheduled Retention Examples

TraceCarbon has **no built-in scheduler, no HTTP delete route and no hidden background
job**. `tracecarbon prune` is a CLI-only operator command; when and whether it runs is
entirely up to your host's scheduler. These examples are opt-in templates, not something
TraceCarbon installs or starts.

Read [docs/SECURITY.md](SECURITY.md#data-retention-and-deletion) for deletion semantics,
backups, WAL/volume copies and why `--vacuum` is not a forensic guarantee. This page is the
deployment recipe; it does not add a new retention policy.

## Safety checklist before scheduling

1. **Back up first if the data matters.** Use `tracecarbon backup` to take a consistent
   snapshot while the server is running:

   ```bash
   tracecarbon backup backups/tracecarbon-2027-01-02.db --db data/tracecarbon.db
   ```

   You can also use `sqlite3 <db> ".backup <dest>"`. To copy the database file directly,
   shut down the server and any other writers cleanly first. Follow the same
   [retention policy for backups](SECURITY.md#data-retention-and-deletion).
   `tracecarbon prune` does not touch earlier backups. See
   [Backup and restore](DEVELOPMENT.md#backup-and-restore) for restore steps.
2. **Run the exact dry-run first.** It uses the same predicates as the real run and deletes
   nothing:

   ```bash
   /usr/local/bin/tracecarbon prune --db /var/lib/tracecarbon/tracecarbon.db \
     --older-than 30d --dry-run
   ```

   Check the JSON `counts` and `total_rows`. `--older-than` is one positive integer and one
   unit (`s`, `m`, `h`, `d` or `w`); compound or fractional values are rejected with exit `2`.
3. **Know what ages out.** Rows strictly older than `now - --older-than` are deleted in one
   transaction: `observations`, `spans`, `allocation_runs`, `sci_reports`, plus current
   allocations/unattributed slices and archived `allocation_history` shares whose parent
   observation or run is old or missing. Rows exactly at the cutoff are kept. SCI reports
   are stored snapshots and are not recomputed; exported CSV files and backups are outside
   the database and are not pruned.
4. **Do not run `--vacuum` while the server is busy.** It rebuilds the SQLite file after the
   delete commits and needs exclusive access plus free disk space. Without it, the delete
   commits and freed pages remain in the file. Schedule `--vacuum` separately only with
   writers stopped or quiesced if you need file shrinkage.
5. **Keep the output.** Dry-run and real runs print JSON counts and a non-dry-run `NOTE` on
   stderr. Capture both stdout and stderr in a log or the service journal, and alert on a
   non-zero exit if that matters to your operation.

Run one real command manually before enabling any timer, and check its counts.

## Linux: systemd timer

Templates are in [`deploy/retention/`](../deploy/retention/):

* `tracecarbon-prune.service` runs the prune once as the `tracecarbon` user. It uses
  `/usr/local/bin/tracecarbon`; edit the path to your virtualenv or installation. It
  deliberately omits `--vacuum`.
* `tracecarbon-prune.timer` triggers the service daily at 03:17 local time with a 15-minute
  random delay and `Persistent=true` (a missed run while powered off can catch up).
* `retention.env.example` defines `TRACECARBON_DB` and `TRACECARBON_RETENTION`.

Sketch of an install (adjust paths and user to match the host):

```bash
sudo install -d -m 0750 -o tracecarbon -g tracecarbon /etc/tracecarbon
sudo install -m 0600 -o tracecarbon -g tracecarbon \
  deploy/retention/retention.env.example /etc/tracecarbon/retention.env
sudo install -m 0644 deploy/retention/tracecarbon-prune.service \
  /usr/lib/systemd/system/tracecarbon-prune.service
sudo install -m 0644 deploy/retention/tracecarbon-prune.timer \
  /usr/lib/systemd/system/tracecarbon-prune.timer
sudo systemctl daemon-reload
# Validate the exact command and window with --dry-run before any real run:
sudo -u tracecarbon sh -c 'set -a; . /etc/tracecarbon/retention.env; set +a; \
  /usr/local/bin/tracecarbon prune --db "$TRACECARBON_DB" \
  --older-than "$TRACECARBON_RETENTION" --dry-run'
# After checking the dry-run counts, run the service once manually, then enable the timer:
sudo systemctl start tracecarbon-prune.service
journalctl -u tracecarbon-prune.service -n 50 --no-pager
sudo systemctl enable --now tracecarbon-prune.timer
systemctl list-timers tracecarbon-prune.timer
```

The service environment file is required (`ConditionPathExists`); the timer stays inactive
until the files are installed and enabled. If your database is owned by the service user,
make sure the configured `tracecarbon` account can read/write it. The second manual
`systemctl start` is a real prune; run the dry-run command first. To use `--vacuum`, stop
the TraceCarbon server or quiesce writers first and add the flag to a separate maintenance
invocation.

## Linux: cron

Use the template in [`deploy/retention/crontab.example`](../deploy/retention/crontab.example)
with `crontab -e`. It uses a dry-run line first, absolute paths (cron has a minimal
`PATH`), and a log file. After checking the log and counts, switch to the non-dry-run line
in the template's comments. Keep `--vacuum` out of a job that overlaps a running server.

## Container deployments

The Compose stack stores the database in the `tracecarbon-data` named volume at
`/data/tracecarbon.db`. Run the CLI inside the running service container, for example from
a host cron/systemd job:

```bash
docker compose exec -T tracecarbon \
  tracecarbon prune --db /data/tracecarbon.db --older-than 30d --dry-run
```

Then replace `--dry-run` with the real invocation once the counts look right. Pruning inside
a container does not delete volume snapshots, image layers or backups.

## Windows: Task Scheduler

Windows Task Scheduler can run the same CLI command on a schedule. Create a task whose
action starts your `.venv\Scripts\tracecarbon.exe` with arguments such as
`prune --db C:\tracecarbon\data\tracecarbon.db --older-than 30d`. Run that exact command
from a terminal with `--dry-run` first. Task Scheduler does not capture console output by
default; wrap the command in a PowerShell script with `*>` redirection if you need a log.
Add `--vacuum` only when the server is stopped. This Windows recipe is guidance only and is
not shipped as a tested scheduled-task template.

## What is intentionally absent

* No HTTP delete or prune endpoint.
* No scheduler, daemon thread or startup hook inside TraceCarbon.
* No retention setting that silently changes `--older-than`, `--vacuum` or the database path.
