# Human writing and agent defaults

This directory contains an expository comparison of good human prose and common
agent defaults. It explains why agent writing can remain fluent while
feeling choppy or semantically sloppy. It is for people, not an installable
agent skill.

The article draws on the collection's work on formulaic prose, word choice,
rhythm, scholarly voice and whole-draft transitions. Find the current
[editing examples](../../../skills/writing/general-writing/references/index.md)
under general writing, alongside separate guidance for
[abstracts](../../../skills/writing/abstract-writing/SKILL.md) and
[papers](../../../skills/writing/paper-writing/SKILL.md).

The article treats agent-like patterns as properties of passages and explores
possible explanations in terms of audience specification, training and local
prediction. These patterns can guide revision. They cannot establish authorship.

The project inherits its preamble and running header from
`../raw-latex-template`. The title card and public metadata commands come from
the same template. The preamble enters through
`preamble/_preamble_includes.tex`; `preamble/commands.tex` defines only the two
labels used for worked revisions.

## Build the article

The editable entry point is the top-level
`human-vs-agent-writing-main.tex`. Build it from this directory:

```sh
latexmk -g -pdf -interaction=nonstopmode -halt-on-error \
  -outdir=build human-vs-agent-writing-main.tex
```

The canonical PDF is `human-vs-agent-writing-main.pdf`. After a successful
build, publish both top-level copies:

```sh
cp build/human-vs-agent-writing-main.pdf human-vs-agent-writing-main.pdf
cp build/human-vs-agent-writing-main.pdf human-vs-agent-writing.pdf
cmp -s build/human-vs-agent-writing-main.pdf human-vs-agent-writing-main.pdf
```

Render the PDF for visual review:

```sh
mkdir -p build/rendered
pdftoppm -png -r 120 build/human-vs-agent-writing-main.pdf build/rendered/page
```

Inspect every page before publishing. Check the margins, page breaks,
headings, examples, page numbers, and table of contents.

## Sources

The document summarizes this repository's adaptations of Siqi Chen's
`humanizer` and Peter Yang's `no-ai-slop`. Both upstream projects use the MIT
License. The companion [acknowledgments](../ACKNOWLEDGMENTS.md) link to the
original projects and the license files.
