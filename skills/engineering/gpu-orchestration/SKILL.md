---
name: gpu-orchestration
description: "Use when scheduling competing GPU experiments, coordinating multi-card handoffs, or improving useful throughput within a shared accelerator budget."
---

# GPU orchestration

Optimize for verified results per allocated GPU-hour under the user's priorities.
Treat a single device lookup or ordinary shell queue operation as a separate task.

## Before allocating

- Identify the actual compute host, allocation and end time, authorized workloads,
  existing scheduler, launchers, locks and other users. Match physical devices
  by stable ID. Never combine unrelated hosts into a local multi-card job.
- Separate preparation from ready work. Stage inputs, compile where safe, check
  the environment, verify resume and define the result to accept. A smoke test
  needing a GPU is its own short job. Keep useful short candidates ready.
- Record owner, priority window, compatible devices, simultaneous count,
  conservative wall bound including startup and save, handback deadline and
  checkpoint policy. Independent seeds can start separately. Preserve same-card
  controls and exclusivity for comparable measurements.

## Decide and hand off

Use the authorized scheduler when present. For cooperating agents without one,
use the [local admission board](board.md) on one agreed controller. A plan is
advisory. One authority grants the entire set together. Never infer ownership
from chat, a low utilization sample, a vanished PID or an expired estimate.

1. Protect the earliest feasible start of ready higher-priority work. Fill
   gaps only with bounded work that fits including cleanup. Replan on changes.
   Flag starvation or an infeasible deadline early. Let CPU-only work yield
   capacity to the training pipeline within the assigned scope.
2. At a natural boundary confirm handback, check the grant and recheck device
   identity, external processes, memory, host pressure, disk, thermal limits and
   competing waiters **inside the existing launch guard**. Use nonblocking locks in stable device order.
   Acquire the full set or unwind. Keep the original guard through worker exit. Unknown evidence
   blocks a new start. Never bypass site policy or replace a live lock protocol.
3. No forced preemption. Early handback requires explicit job permission,
   a verified restorable checkpoint and a cooperative stop. On disconnect,
   reconcile the original job, PID/start time, locks and outputs before retry.
   A failed launch also needs reconciliation. Verify release before closing
   the grant. Queue completion and scientific acceptance are separate checks.

## Measure and report

Partition allocated device time once into useful work, startup or stalls,
other occupancy, confirmed idle and unknown. Report sample coverage. Compare
matched workloads using steps or samples per second, time to accepted result
and accepted experiments per GPU-hour. Separate cold from steady-state costs.
Inspect input, simulation, synchronization and checkpoint stalls before adding
cards. Reject speedups that break validation or change the comparison.

Report active owners, next boundary, blocked jobs and reasons, verified
artifacts and uncertainty. Keep host identities, ranks and live state outside
the skill. Only share authorized scheduling metadata.
