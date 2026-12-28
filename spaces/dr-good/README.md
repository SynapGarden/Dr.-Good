---
title: Dr. Good
emoji: 🩷
colorFrom: pink
colorTo: blue
sdk: gradio
sdk_version: 5.42.0
app_file: app.py
python_version: "3.12"
header: default
pinned: false
license: apache-2.0
short_description: Trial prep and research. Not medical advice.
models:
  - SynapG/dr-good-kermt-admet
---

![Dr. Good](logo.png)

# Dr. Good

**Start with a condition.** Type a specific disease name, choose a suggestion, and press **Search**. Suggestions come from the National Library of Medicine’s [MeSH 2027](https://www.nlm.nih.gov/databases/download/mesh.html), sometimes displayed under a familiar name like **Type 2 diabetes**. The page filters suggestions in the browser. The Space receives the selected public term, not what you type while searching.

**Search** opens the matching ClinicalTrials.gov listings without an API key or a model. Recruiting trials are listed first. **Show Open Trials** shows only studies listed as looking for participants. Enter a US ZIP code to keep trials with a site nearby. Use the page numbers under the listings to browse more results. Each listing links to the official study record for eligibility rules, locations, and any contact details the study has posted.

If the registry lists recruiting trials, check the studies you want to ask about, then choose **Prepare a note for my care team**. The note uses only those public trial titles, NCT numbers, statuses, and ClinicalTrials.gov links. It does not include a name or other personal health information, and it does not say that a trial is appropriate.

Keep personal health information off this public Space. There are no patient forms, medical uploads, or unrestricted clinical searches. The Space lists public trial records and general questions for a care team. It does not diagnose conditions, interpret test results, or recommend treatment.

For **Leptomeningeal metastases**, **Open deeper research** reveals the separate preclinical workflow. Use **1. Find clinical trials** (cited studies with posted results), **2. Look up drug targets**, optional **3. Score molecules with my NVIDIA key**, and **4. Build the report**. **Run the leptomeningeal example** does Steps 1, 2, and 4 with no key.

Stage C scores small molecules given as SMILES. Vaccines, antibodies, and other large molecules stay outside that path. A provider safety or policy refusal is a hard stop, and no substitute scores are written. The optional [NVIDIA key](https://build.nvidia.com/settings/api-keys) is sent only by Step 3. Scoring, cancelling, returning to the trial listings, and leaving or reloading the page clear the box. The key is not stored as a Space secret or written into the report. An in-flight provider call can finish or hit the 12-minute budget.

This public demo caps work so hosted hardware stays on the free tier: 8 deep-read trials, 6 drugs, and 1 Stage C molecule with 2 analogs. Stage C also has a 12-minute public-demo budget. Use **Cancel** to stop a run. One public step runs at a time. If another visitor is already running a step, your click waits in line. The page shows a working status while a step runs, and Gradio shows your place in the queue if you are waiting. Trial results and the downloadable PDF list each study as a short block, with a few posted outcome values and a ClinicalTrials.gov link for the full table.

**4. Build the report** runs the published KERMT ADMET model on this Space's free ZeroGPU hardware. Step 3 remains optional and still needs a visitor NVIDIA key for MolMIM, DiffDock, and Boltz-2. If Stage C did not run, KERMT scores the small-molecule SMILES found in Step 2. Vaccines, antibodies, and other large molecules stay outside that path. KERMT numbers are hypotheses, not clinical proof. The weights are for non-commercial research use.

See `DISCLAIMER.md` and `POLICY.md`.
