---
name: remote-probe
description: "Use when explicitly asked for a one-shot, read-only metadata check of a known host, job, or experiment artifact."
disable-model-invocation: true
---

# Remote probe

Run [snapshot.py](scripts/snapshot.py) from this package on the controller.
Use a trusted SSH alias and the independently known target hostname. A hostname
check catches misrouting. Keep SSH host key verification enabled. Omit
`--ssh` to sample locally.

```bash
python3 -I -B "$SKILL_DIR/scripts/snapshot.py" --ssh "$ALIAS" --host "$EXPECTED_HOST" \
  --pid "$PID" --log "$LOG" --artifact "$CHECKPOINT"
```

Request only relevant fields. Repeat PID or absolute path flags as needed.
Optional `--mem`, `--disk /path` and `--gpu` report host resources. Use
`--pueue-id ID` only after verifying the client's daemon and profile. A
queue can point to a different host. The probe reports phase only. Confirm
the actual result separately for a finished task.

Match the host, job ID and PID start time to the original run. Leave unrelated
processes alone. A missing PID, fresh log or disconnected client cannot
establish job completion. Check the queue for pending work before considering
a retry. Distinguish access errors and transport failures from job state.
Keep unknowns explicit and compare with a previous sample when reporting
progress. For two saved samples use the local
[comparison tool](scripts/compare.py) with the older file first.
No automatic polling, cleanup or resubmission.

For exit codes, platform differences and limitations see [the field guide](fields.md).
