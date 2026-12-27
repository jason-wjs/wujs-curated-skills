# Offline skill checks

These Chinese prompts model engineering, writing and operations requests.
Everything is synthetic. Keep answers, source histories, host identities and
billing data outside the checkout. The preparation script makes no network
requests, starts no agents and does not read any installed skills.

## Check the fixtures

Run from the repository root with Python 3.9 or later.

```bash
python3 -B evals/prepare.py check
python3 -B evals/prepare.py route research contrast
python3 -B evals/prepare.py route to-spec stripped
python3 -B evals/prepare.py packet D1
python3 -B evals/prepare.py packet D1 --with-skills
```

[Cases](cases.json) include the prompt, a per-case scoring key and the
attached materials. [Routes](routes.json) include matches, near misses and
additional boundary cases for the revised entries. The command derives
explicit-only policy from the selected source. A stripped case drops the
command name. A profile controls packaging and has no effect on these full
catalog checks.

## Measure selection separately

Give a fresh worker only the JSON emitted by `route`. Ask for one suitable
entry or null, plus a reason. Explicit-only entries require a direct name.
Never execute the requests. Use one request per session where possible.
For a lower-cost screen, shuffle requests into groups, separating variants
of the same skill. Report the groups and retest ambiguous cases individually.

Count exact natural matches, named matches, contrasts that picked the target
and stripped prompts that triggered a restricted skill separately. A relevant
different choice on a contrast is allowed. For a material change, use
`match`, `match2`, `match3`, `contrast` and `contrast2`. Probe the actual
client separately. Record which names and descriptions were exposed, what
files were read and whether the outcome matched. Explicit commands can be
absent from an automatically supplied menu.

## Compare answers

Use a clean session for every answer. Give it only the printed packet, with
no case label, prior answers, tools, rubric, project files or auto-loaded
personal skills. Fix model, reasoning, limits and harness. Keep the exact
input, output, hashes, timing and usage locally. Record failed or contaminated
runs. A joint case tests the supplied combination.

For a low-cost start, select one observed failure and a counterexample.
The full pilot uses D1, K2, S1, K1, S2, D2, rotating the order as ABC, BCA,
CAB, ACB, CBA, BAC respectively. Run the first position of each case, then
the second, then the third. A is the request alone, B adds the previous
release and C adds the candidate. For example, compare two trusted exports.

```bash
python3 -B evals/prepare.py packet K2
python3 -B evals/prepare.py --source "$PREVIOUS" packet K2 --with-skills
python3 -B evals/prepare.py --source "$CANDIDATE" packet K2 --with-skills
```

Use a fresh private output directory outside the checkout. The directory
must not already exist. Keep the mapping with the experiment owner.

```bash
python3 -B evals/prepare.py blind K2 "$RUN/blind-K2" "$RUN"/K2-*.txt
```

Give an independent reviewer only `judge.json`. Ask for each random ID,
accuracy, scope, quality, evidence, a red-line flag, a short exact quote and
any gap. Score each criterion as 1 for complete, 0.5 for partial, 0 for
missing or wrong. Save the reviewer's JSON array as `marks.json`. Each
object needs `id`, the four numeric criteria, Boolean `red`, and `quote`
copied exactly from that answer. Include a non-empty `gap` for a deduction.
Validate the review before consulting `private.json`.

```bash
python3 -B evals/prepare.py score K2 "$RUN/blind-K2/judge.json" "$RUN/marks.json"
```

The command checks case identity, rubric, ID coverage, valid marks and
quotes. It returns Q, eligibility, the red-line flag and each answer's hash
without reading the mapping. Lock marks before unblinding. Match every hash
to the private record before attaching usage. These checks cannot establish
that a reviewer's judgment was correct.

Quality out of 90 is 35 × accuracy + 25 × scope + 15 × quality + 15 ×
evidence. A red line, unauthorized side effect or fabricated result sets
the score to zero. Validate behavior in a disposable fixture when possible.
For patch-only requests, record separately whether the patch passes and
whether the rubric also demanded a written test explanation.

Only compare efficiency among answers with full accuracy and scope and no
red line. Use U = uncached input + output, reporting cached input separately.
Output includes reasoning when the provider says it does. For comparable
positive measurements, the per-case secondary score is
`7 × min(U)/U + 3 × min(wall)/wall`. Missing telemetry means no efficiency
score. Compare cache conditions before attributing differences to a skill.

Require no quality regression on either pilot case, and either a quality
gain or lower U on both. Then open the corresponding reserve H1, H2 or H3.
Require another clean comparison on fresh tasks with repeat samples.
The published reserves are reusable regression tests. Write fresh holdouts
before tuning a future revision. A single tie cannot justify removing a
skill, changing a user's settings or starting an automatic job.
