---
name: deslop
description: "Use when simplifying a diff with unnecessary defensive branches, fallback behavior, or abstraction."
---

# Simplify a diff

Use the requested base and include relevant working changes. Trace each suspect guard, retry or fallback to a supported input or reachable failure and its caller. A test added alongside a speculative branch cannot establish that requirement by itself.

Remove redundant internal checks and hidden failures locally. Preserve external validation, security checks, cleanup and required recovery. Resolve uncertain contracts before removal. Respect review-only scope.

Check the affected behavior without weakening tests or suppressing type errors. Report what changed, what stayed protected and what remains unverified.
