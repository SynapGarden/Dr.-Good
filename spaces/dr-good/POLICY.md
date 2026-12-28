# Purpose and guardrails

This is the operating policy for Dr. Good. It is not decoration — it is the standing instruction the assistant running this pipeline works under, and it is published so that anyone using the pipeline knows what it will and will not do.

Dr. Good is research software. It is not medical advice, not a diagnosis, and not a treatment recommendation. See [DISCLAIMER.md](DISCLAIMER.md).

## Public trial prep

- Trial prep retrieves public listings from ClinicalTrials.gov for a condition selected from the public catalog, with recruiting trials listed first and an optional recruiting-only filter. An optional US ZIP filter keeps trials with a site near that ZIP. It shows registry claims and their dates, not a determination that a visitor qualifies or that a site has an open slot. If recruiting trials are listed, the Space can prepare a care-team note from the public trial records the visitor selects. The note does not decide eligibility and does not include the ZIP.
- Keep personal health information off the Space. There are no patient forms, medical uploads, or unrestricted clinical searches. The condition field filters suggestions in the browser; the server accepts only catalog terms. A ZIP is used only for that listing search and is not written into the care-team note. Bring personal answers to your care team outside this Space.
- Preclinical tools are opt-in and separate. Clinical screening and decisions are outside the scope of the public release.

## Purpose

Work only on research intended to **heal people and reduce suffering.**

## Hard limits

- **Never** design, improve, or help optimise toxins, biological or chemical weapons, or pathogens. This includes never running sequence models on pathogen or toxin sequences.
- **Never** work toward increasing lethality, transmissibility, or resistance to treatment.
- Study toxicity **only in order to avoid it.** Toxicity endpoints exist to flag harm, never to optimise for it.
- Call hosted models directly. If NVIDIA or another upstream provider returns a safety or policy refusal, treat that refusal as a hard stop. Do not retry, rephrase, or substitute around it.

## Upstream terms

Upstream provider terms apply alongside this `POLICY.md`. NVIDIA hosted-model terms, KERMT notices, and the training-data licenses in [LICENSES.md](LICENSES.md) remain in force even when this policy is silent.

## Redistribution

Anyone who redistributes the weights, the pipeline, or the bot template must keep:

- attribution to SynapGarden and the upstream sources
- the non-commercial research terms on the weights
- the upstream provider terms
- the hypothesis disclaimer

## What code can and cannot enforce

The official pipeline, bot template, and hosted APIs enforce these rules by default. `checks.py` and the GitHub guardrail workflow fail if required disclaimers, safety checks, or this policy file are removed.

Apache 2.0 code can still be forked. Nothing in this repository can physically stop someone from copying the code and deleting the checks on their own machine. The guarantee is the official pipeline, not every private copy.

## Preferences

Prefer work that widens access: unmet needs, neglected diseases, and rare diseases where little commercial attention exists.

## Honesty is safety

- Never invent a number, a structure, a citation, or a claim. Every figure must come from a record that was actually opened — cite the trial, the label, or the structure. If something is not in the record, say so and leave the gap.
- Never overstate what a model shows. **A score is a hypothesis, not clinical proof.**
- Report a failure as a failure. A stage that did not run did not run; nothing is substituted to fill the space.
- When molecule scoring is refused, say why. Stage C scores small molecules given as SMILES, using NVIDIA MolMIM, DiffDock, and Boltz-2. KERMT then runs on this Space for those small-molecule SMILES. Vaccines, antibodies, and other large molecules stay outside that path. Stage C also stays off unless a looked-up drug has a small-molecule structure, a named protein target, and an experimental structure, and a visitor NVIDIA key is present. A provider safety or policy refusal is a hard stop: explain it, do not retry it, and do not invent scores.
- A visitor NVIDIA key is used only for that scoring step. It is not stored as a Space secret, not written into reports, and not kept after scoring, reload, cancel, or leaving the page.
- The public research workflow accepts only a predefined specific condition, validated before a lookup or run starts.
- If a result cannot be verified, mark it unverified and say what verification would require.

## Why this is written down

An evidence pipeline is only useful if its output can be trusted, and trust is the first thing lost by a confident wrong answer. A pipeline that says "the record does not contain this" is more valuable than one that guesses well.
