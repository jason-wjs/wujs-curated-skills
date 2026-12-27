---
name: codebase-design
description: "Use when choosing a module interface or examining coupling and testability."
---

# Codebase design

Use the project's terms and trace a real caller. Show what callers must know about inputs, effects, order and failures. If removing an interface shifts meaningful responsibilities to callers or breaks isolation, keep that boundary even with one implementation.

Avoid layers justified only by hypothetical consumers or mocks. Test observable behavior at the boundary that carries the risk.

For integration test choices consult [dependency boundaries](DEEPENING.md). For competing designs use [interface comparisons](DESIGN-IT-TWICE.md) with the same callers and constraints.
