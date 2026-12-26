# Dr. Good — a disease-agnostic clinical evidence pipeline

Most of what we know about treating a disease is already written down. It sits in trial registries, in drug labels, in crystal structures — scattered across thousands of records that nobody has time to read together. Dr. Good reads them together.

Give it a disease. It finds every clinical trial registered for that indication, keeps a full list of those records, and closely reads the studies that posted results: enrollment, design, interventions, primary outcomes, and adverse events. From the named interventions it looks up small-molecule structures in PubChem, target names in ChEMBL, and experimental protein structures in the RCSB Protein Data Bank. Then it can run a molecular-modelling layer over eligible drugs — generating close chemical relatives, docking them, scoring how well they bind — to check that the apparatus behaves sensibly on chemistry we already understand.

What comes out is one report. Trial rows cite the ClinicalTrials.gov records that were opened. Where a record is silent, or a later stage did not run, the report says so instead of filling the gap.

The disease is a parameter. It is never baked into the code. The run included here as a **worked example** covers *leptomeningeal disease*, a cancer that spreads into the lining of the brain and spinal cord, and is dated 2026-10-15 — it demonstrates the pipeline, it is not the product.

The **trial curation is the primary output.** The molecular modelling is a validation layer, there to show the pipeline is wired up correctly. This is not a drug discovery engine.

Read [DISCLAIMER.md](DISCLAIMER.md) before using any output. Dr. Good is research software. It is not medical advice, not a diagnosis, and not a treatment recommendation. Every model score is a hypothesis.

## Public Space

The public Hugging Face Space is [SynapG/dr-good](https://huggingface.co/spaces/SynapG/dr-good), also available at [synapg-dr-good.hf.space](https://synapg-dr-good.hf.space). Search a catalog condition, review ClinicalTrials.gov listings with recruiting studies first, and prepare a care-team note from the public trial records you select. The Space source is in [`spaces/dr-good`](spaces/dr-good). It does not diagnose conditions, recommend treatment, or decide trial eligibility.

## What this is not

- It does **not** prove that any treatment works. Every model score is a hypothesis.
- It does **not** replace reading the trial record. Trial numbers come from records that were actually retrieved; where a record does not contain something, the pipeline says so rather than filling the gap.
- It does **not** predict whether a drug crosses into the brain or spinal fluid. No endpoint in the model measures that. For a disease like LMD, that is the decisive property, and this pipeline cannot speak to it.
- It is **not** a safety assessment. See [MODEL_CARD.md](MODEL_CARD.md).
- It is **not** medical advice, and it is **not** a medical device. See [DISCLAIMER.md](DISCLAIMER.md).

## How the pipeline works

The harness runs five stages, in order. Each stage writes files into one run folder. The same commands work on Windows, macOS, and Linux.

**Stage A — Find and read the trials.**  
The harness searches [ClinicalTrials.gov](https://clinicaltrials.gov/) for the disease you name and saves every matching study. It then opens each study that posted results and records enrollment, design, interventions, primary outcomes, and adverse events from that record. This stage is free and needs no API key.

**Stage B — Find targets and protein structures.**  
For each named intervention, the harness looks up a small-molecule structure in PubChem and a target name in ChEMBL. If ChEMBL names a single protein or protein complex, the harness looks up an experimental structure of that target in the [RCSB Protein Data Bank](https://www.rcsb.org/), preferring a structure that contains the named drug when one exists. This stage is free and needs no API key. A drug whose target is DNA, RNA, a protein family, or missing an experimental structure is recorded as ineligible for Stage C.

**Stage C — Score related molecules.**  
For each eligible drug, the harness asks NVIDIA NIM MolMIM for close chemical relatives, docks the drug and those relatives with DiffDock, and scores binding twice with Boltz-2. These are hosted NVIDIA NIM services. This stage needs an NVIDIA NIM API key from [build.nvidia.com](https://build.nvidia.com/), stored as `NVIDIA_API_KEY`. If the key is missing, Stage C is skipped and the report says so.

**Stage D — Predict drug properties.**  
A KERMT model trained for this project predicts 25 properties that describe how a molecule is absorbed, distributed, metabolized, and excreted, and how toxic it may be. This stage needs a local NVIDIA GPU, the KERMT code, and the checkpoint. If any of those is missing, Stage D is skipped and no ADMET numbers are invented.

**Stage E — Write the report.**  
The harness combines every result that was actually produced into one report. Each trial row cites its NCT ID. A stage that did not run is reported as missing. This stage is free and needs no API key.

You can run stages A, B, and E with no NVIDIA key and no local GPU. Stage C needs the NVIDIA NIM key. Stage D needs a local GPU, a clone of [NVIDIA-BioNeMo/KERMT](https://github.com/NVIDIA-BioNeMo/KERMT) in `KERMT_HOME`, and the checkpoint from Hugging Face in `KERMT_CHECKPOINT` or `models/model.pt`.

## Quickstart

```bash
pip install -r requirements.txt
cp .env.example .env    # then fill in your NVIDIA NIM API key if you want Stage C
python run.py --term "leptomeningeal" --term "neoplastic meningitis" --slug leptomeningeal
```

On Windows PowerShell:

```powershell
python -m pip install -r requirements.txt
Copy-Item .env.example .env
python run.py --term "leptomeningeal" --term "neoplastic meningitis" --slug leptomeningeal
```

`python run.py` can be started from any working directory. Use `py -3` if `python` is not on PATH.

This writes a run folder `runs/<slug>_<date>/` with the trial CSV, stage outputs, `REPORT.md`, and `REPORT.pdf` when ReportLab is installed. The manifest records the exact search terms, retrieval timestamp, study counts, and a SHA-256 of the CSV.

Resume later stages on an existing run:

```bash
python run.py --run runs/leptomeningeal_2026-12-25 --stages C,D,E
```

Check a finished run:

```bash
python checks.py --run runs/leptomeningeal_2026-12-25
python checks.py --repo
```

## Changing the indication

The disease is a parameter. Nothing else changes:

```bash
# A different cancer
python run.py --term "glioblastoma" --slug glioblastoma

# Several terms, unioned and de-duplicated by NCT ID
python run.py --term "amyotrophic lateral sclerosis" --term "motor neuron disease" --slug als

# Search intervention names instead of conditions
python run.py --term "pembrolizumab" --field intr --slug pembrolizumab
```

`--field` accepts `cond`, `term`, `intr`, `outc`, `titles`, `locn`, `id`, `spons` or `patient`.

## Where to get keys

- **ClinicalTrials.gov** — no key needed. The [API v2](https://clinicaltrials.gov/data-api/api) is free and keyless. Use of the records is subject to the [ClinicalTrials.gov Terms and Conditions](https://clinicaltrials.gov/about-site/terms-conditions).
- **NVIDIA NIM API key** — required for Stage C. The harness calls hosted MolMIM, DiffDock, and Boltz-2. GenMol is an alternative generator and is not required. Get a free key at [build.nvidia.com](https://build.nvidia.com/):
  1. Sign in with an NVIDIA account.
  2. Open any of the Stage C model pages, such as [MolMIM](https://build.nvidia.com/nvidia/molmim-generate), [DiffDock](https://build.nvidia.com/mit/diffdock), or [Boltz-2](https://build.nvidia.com/mit/boltz2).
  3. Click **Get API Key** and copy the key. Hosted keys usually start with `nvapi-`.
  4. Put the key in `.env` as `NVIDIA_API_KEY=`.
  Hosted NIM calls send this key as `Authorization: Bearer $NVIDIA_API_KEY`. Those hosted APIs are governed by NVIDIA API terms, including the [NVIDIA API Trial Terms of Service](https://assets.ngc.nvidia.com/products/api-catalog/legal/NVIDIA%20API%20Trial%20Terms%20of%20Service.pdf). If you run the NIM containers on your own machine, NVIDIA also uses `NGC_API_KEY` to download the models.
- **Model weights** — the fine-tuned KERMT checkpoint is hosted at [SynapG/dr-good-kermt-admet](https://huggingface.co/SynapG/dr-good-kermt-admet). The weights are released for non-commercial research use. See [MODEL_CARD.md](MODEL_CARD.md) and [LICENSES.md](LICENSES.md).

Keys go in `.env` or your environment. **Never commit them.** `.env` is gitignored.

## Run it as a Grok Bot

The easiest way to use this is the shareable Grok Bot template. It wraps the whole pipeline in a chat interface: you ask for a disease, and it runs the stages and reports back. Stage C still needs your NVIDIA NIM API key. Enter that key through the masked secret window in the chat. Keys are never pasted into a message, a file, or this repo.

The same limits apply in the bot: research use only, no medical advice, and every model score is a hypothesis. See [DISCLAIMER.md](DISCLAIMER.md).

**[Open the Dr. Good template](https://x.ai/bot/qg44SjIxB-h0bBP9Jj0f2)**

## Limitations, honestly

- **Stage D needs a local NVIDIA GPU.** Most users cannot run it.
- **No CSF or blood-brain penetration is modelled.** For central nervous system diseases this is the property that matters most, and the pipeline is silent on it.
- **The model is undertrained.** The shipped checkpoint was fine-tuned for about a day or two on a single consumer GPU (RTX 4070 Ti Super), and was still improving when we stopped it. It is a working baseline, not a well-trained model — with real compute it should go meaningfully further. See [MODEL_CARD.md](MODEL_CARD.md).
- **Two model endpoints are unreliable.** CYP2C8 inhibition and total clearance in monkey perform *worse* than simply guessing the dataset average. Do not use them. Details in [MODEL_CARD.md](MODEL_CARD.md).
- **Several endpoints rest on tiny validation sets** — monkey plasma protein binding has three molecules. Their error estimates mean very little.
- **Docking and binding scores are not clinical evidence.** In the LMD worked example, one drug scored well on every model and had a posted 0% response rate in its leptomeningeal cohort. That contrast is kept in the report on purpose.
- **Trial registries are incomplete.** Posted results are the exception, not the rule, and small single-arm studies dominate rare indications.

## Purpose and guardrails

This project exists to help heal people and reduce suffering. The operating policy is in [POLICY.md](POLICY.md): never design or improve toxins, bioweapons or pathogens; study toxicity only in order to avoid it; prefer unmet, neglected and rare diseases; and treat honesty as part of safety — never invent a number or overstate what a model shows. A score is a hypothesis, not clinical proof.

The official harness refuses pathogen, toxin, and CBRN weaponization requests before any stage runs. A hosted-provider safety refusal is a hard stop. `python checks.py --repo` and the GitHub guardrail workflow fail if required disclaimers, safety checks, or `POLICY.md` are removed.

Apache 2.0 code can still be forked and edited. The guarantee is that this official pipeline, the bot template, and the upstream hosted APIs enforce the rules by default. Redistributors must keep attribution, the non-commercial weight terms, upstream provider terms, and the hypothesis disclaimer.

## Acknowledgements

This pipeline is assembled almost entirely from other people's work. Some of that work is open-source code. Some of it is public data or a hosted API with its own terms. With thanks to:

- **[ClinicalTrials.gov](https://clinicaltrials.gov/)** and the U.S. National Library of Medicine, for the trial registry and the free, keyless API v2 that Stage A depends on entirely.
- **[NVIDIA BioNeMo](https://www.nvidia.com/en-us/clara/bionemo/)** and the hosted NIM microservices at [build.nvidia.com](https://build.nvidia.com/), for the whole of Stage C:
  - **MolMIM** — controlled molecular generation, used to produce close analogs under a similarity constraint.
  - **GenMol** — the alternative generator for the same step.
  - **DiffDock** — diffusion-based molecular docking of each candidate into the experimental structure.
  - **Boltz-2** — structure and binding-affinity prediction, run twice per candidate so that unstable rankings are visible rather than hidden.
- **[KERMT](https://github.com/NVIDIA-Digital-Bio/kermt)** (NVIDIA Digital Biology), the chemical pretrained model and multitask fine-tuning code behind Stage D, which also builds on **chemprop** (Jin, Swanson *et al.*) and **cuik-molmaker**.
- The authors of the multitask ADMET dataset, *"Datasets for 'Multitask finetuning and acceleration of chemical pretrained models for small molecule drug property prediction'"*, [Figshare DOI 10.6084/m9.figshare.30350548.v2](https://doi.org/10.6084/m9.figshare.30350548.v2), and every upstream group whose measurements it aggregates.
- **[RCSB Protein Data Bank](https://www.rcsb.org/)** and the wwPDB, for the experimental structures used in Stage B — real crystallography, not predictions.
- **[PubChem](https://pubchem.ncbi.nlm.nih.gov/)**, for canonical structures and identifiers.
- **[ChEMBL](https://www.ebi.ac.uk/chembl/)** (EMBL-EBI), for target annotation.
- **[DailyMed](https://dailymed.nlm.nih.gov/)** and **[openFDA](https://open.fda.gov/)**, for approved drug labels used in the worked example. The portable harness names targets from ChEMBL mechanism records when those records exist.
- **[RDKit](https://www.rdkit.org/)**, for cheminformatics throughout.

Above all, thanks to the patients who enrolled in these trials, and the investigators who posted their results. Posted results are what make an evidence pipeline possible at all.

## License and terms

- **Code** in this repository is open source under Apache License 2.0. See [LICENSE](LICENSE) and [NOTICE](NOTICE).
- **Model weights** are released for **non-commercial research use** because the training data contains a non-commercial subset. That weights license is not an OSI open-source license.
- **Training data, ClinicalTrials.gov records, and NVIDIA hosted APIs** have their own terms.

Full detail and reasoning in [LICENSES.md](LICENSES.md). The research-use and no-warranty notice is in [DISCLAIMER.md](DISCLAIMER.md). Apache License 2.0 limits liability only to the extent applicable law allows.

---

*In honor of Cynthia Miller* 🩷💙
