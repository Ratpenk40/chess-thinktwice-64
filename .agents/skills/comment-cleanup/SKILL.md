---
name: comment-cleanup
description: Clean or audit scientific comments, docstrings and notebook prose in Python, R, Jupyter, R Markdown and Quarto. Use on explicit request to remove implementation history and redundant narration while preserving scientific reasoning.
---

# Comment cleanup

## Scope
Interpret arguments as instructions to Codex. Combine optional `--audit` with one scope.

- No path → review staged and unstaged changes relative to HEAD, including new nonignored files. Include staged changes even if masked by unstaged edits. Edit only relevant working-tree lines or changed notebook cells. Report index-only issues separately. On an unborn branch use tracked and new nonignored files. Outside Git request a path. An empty diff ends the review.
- Paths → review the named files or directories in full, relative to the caller. Stay inside the project.
- `--all` → review the whole repository. Exclude ignored files, dependencies, generated content, checkpoints, external symlinks and submodules. Never widen the scope on failure.

Include .py, .R/.r, .ipynb, .Rmd and .qmd. Include README.md or AGENTS.md only when explicitly named for review and permitted locally. Exclude skills, manuscripts, response letters, provenance records and research logs in every mode. Respect applicable repository instructions, protected TODOs and privacy restrictions. Never stage or commit.

## Review
1. Inventory eligible files. Read [the review criteria](references/criteria.md). Record the starting diff and retain exact pre-edit contents privately for comparison. Avoid exposing sensitive data. In audit mode use read-only operations throughout, with no files created.
2. Delegate to a fresh `comment-reviewer` subagent. Supply the exact scope, relevant local rules and absolute path to the criteria. Request findings only. If the role is unavailable, delegate to a general subagent with the same read-only assignment. If delegation is unavailable, disclose this and perform a separate review pass yourself. Split large scopes into batches and account for every eligible file.
3. Independently check each finding against the current source and intended use. Reject unsupported changes. Preserve ambiguous scientific statements and flag contradictions. In audit mode report proposals and stop here.
4. Apply accepted prose changes only. Never change executable code without separate explicit approval, including introducing a constant. Leave scientific inconsistencies untouched. No general refactoring. Preserve user edits, file formatting, line endings and notebook serialization. Stop editing a file if its baseline changed during review.
5. Validate every edited file against its exact starting contents. Use [the validation guide](references/validation.md). Revert only your own unsafe changes. Report any unverifiable edits as pending instead of claiming validation.

## Return
Give counts for files reviewed and changed, removals by category, docstrings simplified and Markdown cells rewritten. Distinguish proposed from applied changes. List only actionable exceptions with file and symbol or cell, evidence and proposed decision. Include coverage gaps and validation results. Keep the report in chat.
