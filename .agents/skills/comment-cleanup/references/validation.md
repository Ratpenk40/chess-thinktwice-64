# Validation

Compare each working file with its pre-edit snapshot, including any pre-existing user edits. Inspect the complete patch. Preserve shebangs, encodings, lint and type suppressions, format controls, cell and section markers, roxygen tags, executable examples, tool directives and output-sensitive text. Check for runtime use of docstrings. A syntax comparison alone cannot detect those changes.

For Python and standard Python notebooks run `python -B <skill>/scripts/check.py BEFORE AFTER` on private copies with matching suffixes. Exit 0 means the structural comparison passed. Independently inspect each docstring change. The checker allows true docstring text edits and Markdown source edits. It rejects other notebook field changes. Never execute notebooks. If magics, non-Python kernels or unparseable cells block checking, preserve code cells exactly unless an equivalent language-specific check succeeds. Compare Markdown-only notebook edits by removing only Markdown source from both parsed JSON objects and checking equality.

For R use `Rscript --vanilla -e 'a <- commandArgs(TRUE); stopifnot(identical(parse(file=a[1],keep.source=FALSE),parse(file=a[2],keep.source=FALSE)))' BEFORE AFTER`. Preserve RStudio headings and roxygen directives. For R Markdown and Quarto compare YAML, fences, chunk headers, options, inline expressions, references and executable regions. Apply language checks separately to any edited chunks. Keep unsupported chunks byte-identical. Preserve rendered structure and inspect prose changes in context.

If a parser is missing, defer affected code or docstring edits. Report the gap. Never install dependencies, render reports or rerun analyses for cleanup.
