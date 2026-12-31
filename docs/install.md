# Install and recover curated skills

The shell entry point uses Python 3.9 or newer and the standard library on
Linux and macOS. [manifest.json](../manifest.json) lists the complete packages,
retired names and host selections. A profile is a set of packages to manage.
It never removes excluded entries or changes a client's enablement settings.

## Retired commands

| Old command | How to request the same result |
| --- | --- |
| `$handoff` | Use `$catch-up` for a progress brief. Request a paste-ready continuity note explicitly. |
| `$grill-me` | Use `$grilling` for the interview. Keep the decisions in chat. |
| `$grill-with-docs` | Use `$grilling` and specify the glossary or decision record to update with `$domain-modeling`. |
| `$implement` | Supply the agreed spec, boundaries and acceptance criteria directly. Add `$tdd` only for test-first work. |
| `$writing` | Name the requested output directly, e.g. `$presentation-making` for a talk based on a paper. |

The former style commands `academic-voice`, `anti-defensive-writing`,
`better-usage`, `humanizer`, `non-autoregressive-writing-pass` and
`writing-cadence` now share [general-writing](../skills/writing/general-writing/SKILL.md).
Replace old calls with `$general-writing` followed by the specific problem
and edit scope. See the [example index](../skills/writing/general-writing/references/index.md).
The old names are retired. Check saved prompts and scheduled inputs before
removing old copies. A normal update leaves them in place. Preview the
same targets with `--prune --dry-run` and review every proposed removal.
Use the same options with `--check` to verify a completed migration.

## Choose the target

| Profile | Selection | Typical use |
| --- | --- | --- |
| `workstation` | All 30 | Development, coordination and writing |
| `macbook` | 28, skipping `bootstrap-shared-server` and `teach` | Mobile development and research, including the complete writing set |
| `compute` | 10 named entries | GPU scheduling, diagnosis, design, review, tests, cleanup, catch-up, queue, transfers and explicit server preparation |

Profiles default to Codex user scope. Without a profile, specify at least one
tool and the full catalog is selected. Repeat `--tool` to group targets in one
transaction. For compatibility, `--tool all` selects Codex, Claude Code and
Cursor. Add `--tool agy` explicitly to write the Antigravity discovery
manifest. Cursor defaults to **project** scope. Use the explicit user option
when updating a personal Cursor installation.

```bash
bash scripts/install.sh --profile compute --dry-run
bash scripts/install.sh --profile workstation --tool codex --tool cursor --cursor-scope user --dry-run
bash scripts/install.sh --profile macbook --tool codex --tool cursor --cursor-scope user --dry-run
```

| Target | Destination |
| --- | --- |
| `--tool codex` | `~/.agents/skills/` |
| `--tool codex --scope repo --project DIR` | `DIR/.agents/skills/` |
| `--tool codex --scope legacy` | `${CODEX_HOME:-$HOME/.codex}/skills/` |
| `--tool agy` | Shared `~/.agents/skills/` and an entry in `~/.gemini/config/skills.json` |
| `--tool claude` | `~/.claude/skills/` |
| `--tool cursor --project DIR` | `DIR/.cursor/skills/` and `DIR/.cursor/rules/` |
| `--tool cursor --cursor-scope user` | `~/.cursor/skills/` and `~/.cursor/rules/` |

A project path defaults to the working directory. Cursor gets the optional
`wujs-curated-skills.mdc` bridge. The default copy method installs complete
packages and checks referenced siblings. Human writing guides stay in the
checkout. Avoid parallel Codex user and legacy copies. Two locations can
produce two catalog rows for one name. For Codex targets the installer warns
on selected names in the other user roots (`.agents` and the legacy home).
It leaves those paths alone. A warning does not change the exit status.
It cannot see every plugin or project providing a skill.

### Antigravity in T3 Code

Use `--tool agy` for a fresh installation or a regular update. It also
updates the packages visible to Codex at user scope. A combined
`--tool codex --tool agy` invocation handles the shared directory once.
Use `--scope user` or omit the scope. Run the agy target again when the
selected catalog changes.

If the shared packages are already current, the following commands limit
the change to the discovery manifest and installer records.

```bash
bash scripts/install.sh --profile workstation --tool agy --manifest-only --dry-run
bash scripts/install.sh --profile workstation --tool agy --manifest-only
bash scripts/install.sh --profile workstation --tool agy --manifest-only --check
```

`--manifest-only` requires `--tool agy` alone and rejects `--prune` or any
pending package change. Repeat `--agy-exclude NAME` to omit selected names
from this entry. Use the same exclusions when updating and checking.
Those names remain installed. Native clients can discover the shared
directory independently. The [agy adapter](../adapters/agy/README.md)
describes merging, conflicts and the difference between visibility and
access.

## Preview, apply and verify

Run from a trusted, clean checkout or an exported release. For a clean
initial install or a previously managed copy, keep the same arguments
throughout. Omit `--dry-run` only in an idle window. A lock serializes
installers using the same home, but a running agent can read files between
package replacements. No service restart or configuration change is required
by the installer. Test discovery in a fresh session.

```bash
bash scripts/install.sh --profile compute --dry-run
bash scripts/install.sh --profile compute
bash scripts/install.sh --profile compute --check
```

- `--dry-run` previews additions, updates and explicit removals without writes.
- `--check` exits 0 for matching selected content, 1 for pending actions, or
  2 for a conflict or invalid input. Excluded and third-party packages stay
  outside this comparison. Local permission differences alone do not require
  a content update. The preflight and rollback checks include modes.
- Applications with changes print a local rollback ID. The private
  `~/.local/state/wujs-curated-skills/` holds the installed content hashes
  and a separate directory per transaction. Keep the matching release and
  backup while they might be needed. Nothing is pushed or scheduled.

### First update from an earlier installer

An existing copy that differs from the candidate needs a matching previous
receipt or the **trusted previous source tree**. The baseline must describe
the version installed on this host. A clean export of that commit suffices.
The installer compares the complete package to that baseline, including
extra files and empty directories. An unrecognized package or bridge stops
the whole plan. Inspect and preserve local changes before retrying. Never
use a copy of an unknown destination as its own baseline. An identical
unmanaged package remains unmanaged even if another package changes. Keep
the export available for the next update.

```bash
previous="$(mktemp -d)"
git archive 7f341d2eff8cace3804f12ade25db2aba8711137 -- manifest.json skills adapters | tar -x -C "$previous"
bash scripts/install.sh --profile macbook --baseline "$previous" --dry-run
bash scripts/install.sh --profile macbook --baseline "$previous"
bash scripts/install.sh --profile macbook --check
```

The example covers a host running that particular revision and targets Codex.
Use both user targets when both clients need updates. The following Bash example groups both targets.

```bash
targets=(--profile macbook --tool codex --tool cursor --cursor-scope user)
bash scripts/install.sh "${targets[@]}" --baseline "$previous" --dry-run
bash scripts/install.sh "${targets[@]}" --baseline "$previous"
bash scripts/install.sh "${targets[@]}" --check
```

### Rollback

Set `ROLLBACK_ID` to the ID printed for that host. Use the same project
directory for project installs, or pass `--project DIR`. For a legacy
installation retain the original `CODEX_HOME`.

```bash
bash scripts/install.sh --rollback "$ROLLBACK_ID" --dry-run
bash scripts/install.sh --rollback "$ROLLBACK_ID"
bash scripts/install.sh --rollback "$ROLLBACK_ID" --check
```

Rollback verifies the transaction record, saved originals and current
selected packages first. It restores matching changes and removes only
fresh installs from that transaction. Existing unrelated content remains.
It refuses drift, including mode changes after deployment. A successful
reversal with changes also records a backup. Repeating the original rollback
is a no-op once the original content has been restored.

Use the release that produced the ID. The current installer checks names
against its own active and retired catalog. A backup from an older journal
can restore files without proving they were managed. Those copies need a
trusted baseline before a future change. New records preserve the previous
management status of each restored package.

Staging precedes replacement. The installer attempts to undo a partial
failure and leaves concurrent edits in place when detected. There is no
single atomic switch across packages. After an interruption, inspect the
printed transaction and preview recovery. If it reports a conflict, keep
the backup and the changed copy separate for reconciliation. A verified
backup protects regular files and permission bits. It does not reproduce
running processes, file ownership, open handles, or external settings.

A hard exit can leave one private `.curated-<rollback-id>-<suffix>`
directory per affected client root, beside `skills/`. A normal exit removes
the staging directories. Rollback uses the saved originals in the state
directory and leaves any abandoned staging data alone. Match the ID to
the journal, check for local edits and verify recovery before deciding
what to do with a leftover directory. Avoid wildcard cleanup.

## Compatibility

- `--method symlink` is for a stable development checkout. Source edits then
  affect future reads immediately. A backup of a link restores its target
  string, not the old revision of that target. Copy mode is preferable for
  managed personal deployments.
- A link to the exact local source may be refreshed. Links from the former
  `skills/personal/` locations for `bootstrap-shared-server` and
  `obsidian-vault` are recognized. Foreign links, linked parent directories
  and nested links in copied packages are refused.
- `--include-personal` remains a deprecated no-op.
- `--prune` considers **all retired names** in the chosen roots, even with
  a profile. Omit it for regular upgrades. Excluding a skill from a profile
  never requests removal. Preview first. A matching receipt or a trusted
  `--baseline` listing the retired package and containing its complete
  original tree is required for copies. Unrecognized content or local edits
  block the transaction. For a retired symlink, the exact link target must
  match the installation receipt, even if the target no longer exists.
  Only the link is removed. The destination is untouched. Preserve unknown
  copies for manual review. Never synthesize a baseline from the destination.
  The installer backs up verified removals.

Run `bash scripts/test-install.sh` for disposable offline checks. When the
local Codex CLI is available, run
`python3 -B scripts/check-discovery.py --profile compute --probe-duplicate`.
See [harness compatibility](harness-compatibility.md) for the limits of this
check and [the workflow guide](workflow.zh-CN.md) for practical examples.
