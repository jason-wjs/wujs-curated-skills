# Harness compatibility

Install complete skill directories. References resolve relative to the skill
in both the bucketed source layout and the flat installed layout. Use the
[installation guide](install.md) for profiles, updates and recovery.

| Client | Installer target | Explicit-only declaration |
| --- | --- | --- |
| Codex | `~/.agents/skills/`, project `.agents/skills/` or legacy `$CODEX_HOME/skills/` | `agents/openai.yaml` with `policy.allow_implicit_invocation: false` |
| Claude Code | `~/.claude/skills/` | `SKILL.md` with `disable-model-invocation: true` |
| Cursor | project `.cursor/skills/` or `~/.cursor/skills/` | `SKILL.md` with `disable-model-invocation: true` |
| [Antigravity (agy)](../adapters/agy/README.md) | Shared `~/.agents/skills/` and user discovery manifest | `SKILL.md` with `disable-model-invocation: true` |

Explicit-only commands carry both declarations. The optional Cursor bridge
locates skills. The installer leaves global agent instructions and client
preferences alone. Remote hosts require separate verification.

## Offline checks

```bash
bash scripts/lint-skills.sh
bash scripts/test-install.sh
```

The quick check covers simple frontmatter, invocation parity, catalog and
resources. The complete suite uses disposable homes and exercises 15 install
scenarios, including the old paths, symlinks, copies, explicit pruning and
relative resources. It checks profile selection, sibling dependencies,
conflicts, recovery, interrupted updates and concurrent writers. The agy
checks cover shared packages, inclusion filters, merging existing settings
and rollback of the generated file. Server
bootstrap uses a fake executable. Ledger checks use synthetic projects.
The [evaluation fixtures](../evals/README.md) need no model.

## Check native Codex discovery

```bash
python3 -B scripts/check-discovery.py --profile workstation --probe-duplicate
python3 -B scripts/check-discovery.py --profile macbook
python3 -B scripts/check-discovery.py --profile compute
```

Pass `--codex /path/to/codex` if needed. Each invocation uses a temporary
home, an empty working directory and a local app-server session. It checks
the selected names, paths, descriptions, errors and enabled flags via
`initialize` and `skills/list` without starting a model turn. The optional
duplicate probe then adds one legacy copy inside that same temporary home
and reports the paths returned by the client.

With Codex CLI 0.180.0, clean isolated installations returned 29 entries
on the Linux workstation, 27 on macOS and 9 on the Linux compute host.
A duplicate in the two user roots produced two rows. An enabled native
entry can still be explicit-only. An upgrade may retain excluded copies
and personal disablement rules. Inspect both the returned paths and
the enabled flags before interpreting a difference in counts.

A separate T3 Code session check exposed personal names and paths with
empty descriptions, and omitted explicit-only entries from the implicit
menu. Machine preferences further reduced that menu. These are observations
for the tested environments. Check each new client version.

## Check native Antigravity package validation

```bash
python3 -B scripts/check-agy.py --profile workstation
python3 -B scripts/check-agy.py --profile compute --agy /path/to/antigravity
```

Supply the local binary when `agy` is absent from `PATH`. The check installs
the selected profile in a temporary home, compares the generated names
with the package directories, and runs `plugin validate --strict --json`
on a disposable wrapper. No plugin is installed and no model turn is
started. A note about the wrapper's missing logo is expected.

Verify T3 menu discovery and model use separately. In a fresh T3 session,
compare names, paths and descriptions with the selected manifest entry.
Account for project overrides and other sources. The standalone CLI also
scans the shared root independently of that entry.

## Check the actual session

In a fresh session, inspect the exposed names and description fields.
Use one natural request, a nearby unrelated request and a named command.
Record which skill file and which reference the agent actually read.
Check the result against a specific constraint in the request. Distinguish
a direct file path supplied by the user from automatic selection. Avoid
drawing conclusions from the agent's self-report alone.

The earlier Claude Code check on 2026-09-16 listed 38 commands through an
isolated streaming-control initialization. No current Claude Code model
turn or interactive Cursor load is asserted here. For those clients the
current suite checks installed files, metadata and resource links.
