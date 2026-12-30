# Purpose and guardrails

This is the operating policy for Dr. Good. It is published so that anyone using the trial finder knows what it will and will not do.

Dr. Good is research software. It is not medical advice, not a diagnosis, and not a treatment recommendation. See [DISCLAIMER.md](DISCLAIMER.md).

## Public trial finder

- The finder retrieves public listings from ClinicalTrials.gov for a condition selected from the public catalog, with recruiting trials listed first and an optional recruiting-only filter. An optional US ZIP filter keeps trials with a site near that ZIP. It shows registry claims and their dates, not a determination that a visitor qualifies or that a site has an open slot.
- If recruiting trials are listed, the Space can prepare a care-team note from the public trial records the visitor selects. The note does not decide eligibility and does not include the ZIP.
- Keep personal health information off the Space. There are no patient forms, medical uploads, or unrestricted clinical searches. The condition field filters suggestions in the browser; the server accepts only catalog terms. A ZIP is used only for that listing search and is not written into the care-team note. Bring personal answers to your care team outside this Space.
- This public product does not run molecular prediction or docking models. Those scientist tools live in [SynapGarden/Dr.-Good-Research](https://github.com/SynapGarden/Dr.-Good-Research).

## Purpose

Work only on research intended to **heal people and reduce suffering.**

## Hard limits

- **Never** design, improve, or help optimise toxins, biological or chemical weapons, or pathogens.
- **Never** work toward increasing lethality, transmissibility, or resistance to treatment.
- Clinical screening and treatment decisions are outside the scope of this public release.

## Redistribution

Anyone who redistributes this finder must keep:

- attribution to SynapGarden and ClinicalTrials.gov
- the research-use disclaimer

## What code can and cannot enforce

The official finder refuses pathogen, toxin, and weaponization requests. `checks.py` and the GitHub guardrail workflow fail if required disclaimers or this policy file are removed.
