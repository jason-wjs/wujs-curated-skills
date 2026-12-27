---
name: domain-modeling
description: Use when resolving domain terminology or documenting a consequential architecture decision.
---

# Domain Modeling

Use the glossary for the affected context. If the project has a
`CONTEXT-MAP.md`, follow it to the relevant context. Compare ambiguous terms
with the code and one concrete counterexample. For example, can one line be
cancelled after the rest of an order has shipped? Propose precise names and
ask about a distinction only if the answer changes the model.

Separate observed behavior, agreed language and open questions. For a
discussion or read-only request, keep the result in the conversation. Resolving
a term does not authorize creating files.

When documentation is in scope, follow the project's conventions. Record
agreed terminology and relationships in the appropriate glossary. Use
[CONTEXT-FORMAT.md](CONTEXT-FORMAT.md) for a new glossary. Keep implementation
details in the relevant spec or decision record.

An ADR is useful when a real trade-off is costly to reverse and the choice
would surprise a future reader. Respect projects that keep rationale in
existing documents. Use [ADR-FORMAT.md](ADR-FORMAT.md) only when an ADR fits
the request and project.
