# Antigravity (agy) in T3 Code

The [Antigravity CLI](https://antigravity.google/docs/skills/) reads
`~/.agents/skills/` directly. The [T3 Code 0.1.18 scanner](https://github.com/pingdotgg/t3code/blob/v0.1.18/apps/server/src/provider/Drivers/AntigravitySkills.ts#L28-L37)
also needs a global discovery entry to list this collection in its menu.
Both clients use the same installed packages, including references and scripts.

## Generate the entry

```bash
bash scripts/install.sh --tool agy --profile compute --dry-run
bash scripts/install.sh --tool agy --profile compute
bash scripts/install.sh --tool agy --profile compute --check
```

The installer selects packages from [manifest.json](../../manifest.json),
checks dependencies and installs them at user scope. It writes one entry
in `~/.gemini/config/skills.json` with the absolute shared directory as
`path` and the sorted selected folder names as `include_only`. An absolute
path also works when T3 cannot determine the CLI version. Generate it
on each machine. Repeat the command after changing the selection.

- Use `--manifest-only` with a current installation to prevent package writes.
- Repeat `--agy-exclude NAME` on each invocation for local menu preferences.
  The installer rejects an empty selection because T3 treats an empty
  inclusion list as unrestricted. A client may still discover names from
  the shared directory, another manifest, a project or a plugin.
- Copy mode is the default. In development, `--method symlink` links the
  packages and keeps the generated JSON as a regular file.

## Preserve local choices

An unrelated `entries` or `inherits` list is preserved. Updating a file can
change JSON formatting. A matching personal entry needs no write and remains
unmanaged. The installer refuses malformed JSON, duplicate shared roots,
conflicting personal registrations and edits to a managed file that would
be overwritten. Inspect the existing registration before resolving a conflict.
Use the [transaction ID for recovery](../../docs/install.md). Restoring an
existing file brings back its original bytes and permission bits.

The installer never writes provider-specific profiles or changes a running
client. [T3 profile synchronization](https://github.com/pingdotgg/t3code/blob/v0.1.18/apps/server/src/provider/antigravityAuthSupport.ts#L373-L491)
can inherit the user manifest at launch. A profile with its own settings
may keep them. Check the menu in a fresh session. A listed command may
still require explicit invocation. See [compatibility checks](../../docs/harness-compatibility.md).
