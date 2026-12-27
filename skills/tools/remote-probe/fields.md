# Interpreting a snapshot

The controller and target need Python 3.9+ on Linux or macOS. The SSH path
runs `python3 -I -B -` once with a standard-library collector on stdin.
It does not install files or forward an agent. Use an existing trusted
alias with a noninteractive login. Avoid login banners on stdout. SSH and
the remote host can log normal access. Do not put secrets in arguments.

The JSON object has a host, UTC sample time and requested fields. Sampling
is sequential. Do not treat the fields as simultaneous measurements.

- Exit 0 means the requested observations returned. A PID may be
  `not_observed`, an artifact `absent` or `not_regular`. A process with a
  zombie or sleeping state is still observable. Compare its start time
  (UTC, to seconds) to previous observations before relying on a PID.
- Exit 1 means partial information. Keep the other results. The `unknown`
  list identifies a failing resource or a zero-based request index. A
  missing CLI, timeout or unsupported format can cause this.
  The optional `issues` map records known causes for those entries.
  `permission_denied` reports an OS access error, `not_found` an unavailable
  command or resource, and `command_timeout` an expired local query.
  An ordinary missing log or artifact has state `absent`.
- Exit 2 means invalid arguments (usage on stderr), a host mismatch, or
  no reliable SSH response. Confirm the destination and access before retrying.
  No job outcome follows from any exit code.

When the transport fails, a short `reason` identifies the layer to check.
`ssh_unavailable` means the controller could not run the client.
`ssh_timeout`, `ssh_authentication` and `ssh_host_key` are hints from
recognized SSH diagnostics. Other exit-255 failures use `ssh_transport`.
`probe_timeout` is the deadline for the whole call. `remote_command`
indicates another nonzero client exit. `invalid_reply` means the response
could not be validated. These labels can be incomplete, especially with
localized clients. Never relax host key checking or infer a failed job.

Log and artifact paths return size and modification time for regular files
only. Final symlinks are not followed. Directory components are resolved by
the OS. Disk space is for the requested filesystem. Linux memory uses
MemAvailable where present. On macOS only total physical memory is reported.
GPU utilization can be null and low usage does not identify a free or
unreserved GPU. These are host metrics, not process ownership evidence.

The optional queue check reads the configured client's `pueue status --json`
locally on the target and selects requested IDs from a tasks map. Only
recognized phases leave the collector. It never returns command lines,
environment variables, queue logs or raw stderr. Avoid querying an unverified
daemon. A missing ID can indicate a different queue or a cleaned record.
If the client fails, every requested ID is retained with phase `unknown`.
This allows comparison to reject samples for a different set of jobs.
Duplicate keys in queue data, SSH replies or saved samples make the
corresponding observation unreliable and are rejected.

## Comparing samples

When two probe results are already available as private local JSON files, use
[compare.py](scripts/compare.py) offline. It reads regular files only. Use
matching host and selectors, and increasing UTC sample times. With SSH,
compare the same independently verified destination and queue. A hostname
alone cannot prove that the machine or daemon has not changed.

```bash
python3 -I -B "$SKILL_DIR/scripts/compare.py" "$EARLIER_JSON" "$LATER_JSON"
```

- Exit 0 means comparable observations. Exit 1 preserves partial information.
  Exit 2 rejects malformed, mismatched, empty or out-of-order observations.
  If either observation includes `issues`, both maps appear in time order.
  In the comparison, both sets of indices follow the first sample's order
  for each field, even if the second request listed the paths or PIDs
  differently. Compare timestamps by UTC instant.
- PID identity is reported as `same_start` or `different_start` when the PID
  appears twice. Start time has second precision. A different start rules
  out treating both observations as the same process. For matching starts
  the two `cpu_pct` values are the platform's `ps` estimates. The averaging
  window varies by system, and multithreaded processes can exceed 100%.
- A file size delta measures the path, which could have rotated or been
  replaced. A changed timestamp alone says nothing about useful progress.
  Missing, nonregular or unknown files do not get a synthetic zero size.
- Disk free-space deltas describe the shared filesystem. Memory, GPU and
  queue readings are returned as chronological pairs. Changes in device
  enumeration, host load or task ID reuse need independent verification.

Use a private directory and restrictive permissions if saving snapshots is
in scope. Paths, host identifiers and job metadata can themselves be sensitive.
