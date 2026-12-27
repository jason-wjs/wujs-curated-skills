---
name: deslop
description: "Use when simplifying a diff or checking whether defensive branches, unused code or fallbacks can safely be removed."
---

# Simplify a diff

Use the requested base and relevant working changes. Trace suspect guards,
retries or fallbacks to a supported input or reachable failure. A test written
alongside a speculative branch cannot establish the requirement by itself.

Try to disprove each removal. A symbol with no direct callers may be selected
by a registry, Hydra/YAML target, plugin, CLI launcher, historical checkpoint
or reproducibility script. Check relevant consumers and supported versions.
Keep uncertain paths and say what evidence would settle them. Never load an
untrusted checkpoint or start an experiment to test reachability.

Remove proven redundancy locally. Preserve external validation, security,
cleanup and required recovery. Test observable behavior without weakening
checks. Report protected paths and gaps. For review only, leave files alone.
