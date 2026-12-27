---
name: diagnosing-bugs
description: "Use when investigating a hard-to-reproduce bug, an unclear root cause, or a performance regression."
---

# Diagnose bugs

Identify the reported symptom and the observation that would distinguish plausible causes. Compare under matching conditions. For intermittent failures include frequency, denominator and relevant differences. If the evidence is incomplete, separate observations from hypotheses and name the smallest discriminating check.

For diagnosis alone, report findings without making changes. When a fix is authorized, address the demonstrated cause locally, preserve boundary checks and cleanup, and recheck the original failure. Add a regression test where practical. State any unverified result.

For manual reproduction, the optional [capture template](scripts/hitl-loop.template.sh) must exclude secrets.
