# Cooperative admission board

Use [pool.py](scripts/pool.py) with Python 3.9+ and SQLite on **one trusted
controller**. Every participant calls the same script and local database
there, over SSH if necessary. Use one trusted control account and a private directory (0700) on local disk. Never
sync a live database or open separate copies on different hosts. Owner names
prevent mistakes among cooperating agents, not impersonation. Use a site scheduler
for untrusted clients. No commands, credentials or project paths go in jobs.

The board serializes grants among participants. It cannot launch, stop,
discover or lock actual processes. Existing reservations, external jobs,
site policy and physical checks still bind. Keep existing jobs under their
current guards and feed only verified free devices or expected release times
to the board. Allow a new launch only after both a grant and physical admission.

## Set up one bounded window

Use stable visible device IDs. Lower rank wins, ties follow submission order.
Times are controller Unix seconds. Owner `until` is a hard finish limit for
new work. Only the authorized coordinator may run `policy updated.json`
with the full config to update ranks and cutoffs on the same database.
It preserves current grants and individual request deadlines. Recheck
waiting jobs against the new policy. Device inventory and margin remain
fixed. Never run overlapping authorities. The following synthetic example
runs in a new private directory. Replace the example IDs and bounds.

```bash
pool=/absolute/path/to/scripts/pool.py
db="$PWD/window.db"
until_time=$(( $(date +%s) + 7200 ))
cat > window.json <<JSON
{"hosts":{"train":["A","B"],"lab":["C"]},"margin":45,
 "owners":{"main":{"rank":1,"until":$until_time},"trial":{"rank":2,"until":$until_time}}}
JSON
python3 "$pool" "$db" init window.json
python3 "$pool" "$db" request main pair train --count 2 --seconds 1800 --until "$until_time"
python3 "$pool" "$db" request trial check train --count 1 --seconds 120 --until "$until_time" --eligible A
python3 "$pool" "$db" status
```

Submit only ready work. Use a unique ID per attempt and a realistic deadline
for each request. Cancel abandoned requests promptly with `cancel OWNER ID`.
After uncertain submission inspect `status --all` before any retry. Use
`--eligible` for pinned or compatible devices. Budget startup, work and save
in seconds. The pool adds a positive handoff margin.

## Admit at the next boundary

Start the observation clock on the controller **before** checking the host.
Pass all confirmed free devices for that host. A busy device's `--eta` is
the **earliest** plausible release (a lower bound), unlike the upper bound
on job time. If uncertain, omit it. Never substitute the held job's timeout.
ETAs never authorize launch. After a release, start a new observation in a
later second. A held device reported free requires reconciliation.
A missing joint window can block lower work on overlapping devices, so refresh
the snapshot and resolve missing evidence. Wait for readiness outside the queue.

```bash
observed=$(date +%s)
# Example only. A verified idle, B expected to finish in five minutes.
python3 "$pool" "$db" plan train --observed "$observed" --free A --eta B=$((observed+300))
python3 "$pool" "$db" claim trial check --observed "$observed" --free A --eta B=$((observed+300))
```

Only a successful `claim` returning `held` grants the returned set. Recheck
the exact set under compatible host locks immediately. Respect the returned
absolute end including cleanup. If startup is delayed or guard checks fail,
do not launch. Acquire physical locks in a stable device order with
nonblocking attempts. Unwind the entire set on contention. If no worker
started and all of this attempt's locks are clear, close the attempt with
`release OWNER ID --verified-no-launch --outcome failed`. If an external process
holds a device, withhold it from new observations until resolved. If the
controller is unavailable, existing jobs continue and new board starts wait.

After verifying all processes exited and the devices and locks were released,
record the execution outcome with `release trial check --verified-idle --outcome done`
or use `failed`. The flag is a human or launcher attestation. Record scientific
validation separately. Held jobs never expire into free space. On a crash or
overrun inspect the launcher, PID with start time, scheduler, device processes,
locks and artifacts. Leave uncertain claims held. Keep closed IDs for audit.


Inspect overdue grants and old ready requests at handoff. Reconcile with the
owner or authorized successor. Cancel abandoned ready work only with that
authority. Recovery may let SQLite roll back interrupted transactions on
open. Never delete a journal or recreate a database to clear a conflict.
