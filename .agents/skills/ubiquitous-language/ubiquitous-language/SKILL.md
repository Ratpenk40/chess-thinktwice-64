---
name: ubiquitous-language
description: Build or audit a project glossary, resolve overloaded terms, and agree on names across code, documentation and scientific methods. Use when the user wants to establish shared terminology, clarify a domain distinction, or propose changes to GLOSSARY.md. Skip for routine coding, ordinary use of an existing glossary, and general dictionary questions.
---

# Ubiquitous Language

Help people and agents use the same words for the same concepts. Make distinctions that change how someone reads a result, uses an interface or makes a decision. Leave ordinary language alone.

## 1. Establish context

- Read applicable project instructions and the relevant existing glossary, including any local conventions or glossary map. For a single term, follow that term only. For an initial glossary or audit, sample the main workflows and their inputs and outputs.
- Start with one `GLOSSARY.md` at the project root. Propose a local glossary only when a distinct context needs a meaning that would mislead elsewhere. A subdirectory alone does not establish a new context. Prefer qualified names in the root glossary for occasional differences. Respect existing layouts and reuse shared definitions.
- For a conversation without a repository, work from the supplied material and state the evidence limits. Never claim to have checked unavailable sources.

## 2. Find and challenge terms

Look for recurring concepts, abbreviations, competing names and meaningful distinctions. Compare the user's wording with documentation, schemas, tests, representative code and, where relevant, scientific methods. Follow an important term from its definition to an actual use. Separate intended meaning from observed behavior.

- **Several words for one concept.** Recommend a preferred term using established local usage. Keep useful aliases searchable. Reserve discouraged wording for real confusion.
- **One word for several concepts.** Demonstrate the difference with a concrete edge case. Propose precise names for the distinct meanings. Check whether they coexist in one workflow or belong to different contexts.
- **Conflicting evidence.** Explain what each source implies, cite verified locations and spell out the consequence. Existing implementation, frequency and a prior glossary are all evidence. None alone proves scientific correctness. Ask which definition governs when the evidence cannot settle it.
- **Scientific quantities.** Check the unit of observation, denominator, time origin, units, reference population and observed versus estimated status where they affect meaning. Include formulas only when supported. Do not invent conventions or turn analyses into scientific claims.

## 3. Propose and agree

For a terminology question, answer directly. For glossary work, use the [entry guide](references/glossary-format.md) to present a compact draft or focused diff in chat. Name the proposed file locations. Separate supported entries from unresolved questions. For audits, lead with discrepancies and their impact. If no change is warranted, say so and stop.

Resolve facts yourself. For remaining decisions, group independent questions in a short numbered round. Give a recommendation and a distinguishing example for each. Wait on dependent questions. Use `grilling` if available and helpful, or run the same conversation directly. Skip the interview when the evidence is clear.

**Show the proposed wording and obtain agreement to write before changing any file.** An initial request to build a glossary starts the proposal. Approval of a displayed draft for the named location is enough. If the user only resolves a question, show the revised proposal for approval. A draft-only or audit-only request ends in chat. Never record uncertain definitions as settled.

## 4. Apply only the approved glossary changes

Check applicable instructions and recheck the target for intervening edits. If a conflict affects the proposal, surface it before writing. Preserve existing organization, language and unrelated content. Apply accepted entries only. Create a new glossary only when there are approved entries for it.

Review the diff for duplicated terms, conflicting meanings, broken cross-references, formula or unit mismatches, and unintended files. Report the changed locations and any deferred decisions briefly. Use the agreed wording consistently thereafter within its scope.

Keep renames of variables, functions, columns, files and public interfaces separate and explicitly authorized. Do not change computational behavior, edit `AGENTS.md`, generate decision records or other side files, or commit during glossary work.

---

Adapted from Matt Pocock’s [Domain Modeling](https://github.com/mattpocock/skills/tree/main/skills/engineering/domain-modeling), which incorporates his earlier Ubiquitous Language skill. See the [MIT license](LICENSE).
