# Glossary entries

Use the existing format where possible. For a new glossary, use a short heading, an optional sentence stating scope and natural topic headings only when useful. Default to the project's language. Keep one authoritative definition per concept in each context.

## Minimum entry

Use a preferred term and a definition in one or two sentences. State what the concept means in this project. Explain its relationship to another term where that helps. Avoid circular definitions, lists of code identifiers and generic textbook material.

```markdown
**Shipment**  
A collection of items dispatched together to one destination. A single **Order** may require several shipments.
```

## Optional details

Include only fields that prevent misunderstanding. Omit empty labels. Prefer plain text formulas for simple relationships.

- Add the established abbreviation beside the preferred name. Expand it on first use.
- Include a formula when it defines the quantity. Explain symbols, units and the relevant reference point. If a ratio is displayed as a percentage, distinguish the two scales.
- List accepted synonyms separately from discouraged terms. Terms with different meanings belong under a distinction or in separate entries.
- Qualify a context-specific convention explicitly. Retain a project-wide meaning elsewhere.

## Illustrative scientific entries

The following conventions are hypothetical. Confirm the project's own definitions before using any formula, unit or alias.

```markdown
## Follow-up

**Elapsed time**  
Time between a participant's baseline visit and the visit under consideration.

- Formula — visit time − baseline visit time
- Unit — days
- Also called — time since baseline
- Distinguish from — participant age at the visit

**Completion fraction (CF)**  
The share of enrolled participants who completed the final visit.

- Formula — distinct final-visit completers / distinct enrolled participants
- Unit — dimensionless, expressed on a 0–1 scale
- Avoid — visit completion rate, which could count visits instead of participants
```

Prefer a tiny counterexample when two definitions appear equivalent. For example, if one person contributes four observations and another contributes one, an unweighted mean over observations gives the first person four times the influence. Ask whether the intended quantity weights each person or each observation equally.

## Keep review notes separate

A proposal can include source locations, discrepant calculations, confidence and pending decisions. Leave those in the conversation. Keep implementation code, private identifiers, internal paths and unresolved hypotheses out of the glossary. Never convert an unconfirmed discrepancy into a synonym or a code change.

For an existing glossary, show only additions, changes or proposed removals with enough context to review them. If two meanings really require separate contexts, show each proposed path and its scope. Never create parallel copies of the same entry.
