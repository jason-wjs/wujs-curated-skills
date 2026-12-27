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
- Exit 2 means invalid arguments (usage on stderr), a host mismatch, or
  no reliable SSH response. Confirm the destination and access before retrying.
  No job outcome follows from any exit code.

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
