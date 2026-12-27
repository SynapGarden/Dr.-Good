# Model card — Dr. Good KERMT multitask ADMET model (checkpoint v16)

This is the molecular-property model used by **[Dr. Good](https://github.com/SynapGarden/Dr.-Good)**, a disease-agnostic clinical evidence pipeline. In that pipeline the trial evidence is the primary output and this model is the validation layer — it exists to show the apparatus behaves sensibly on chemistry we already understand, not to discover drugs. It is published on its own at [SynapG/dr-good-kermt-admet](https://huggingface.co/SynapG/dr-good-kermt-admet) in case the weights are useful to someone else.

This model card describes research software. The weights and their predictions are not medical advice, not a diagnosis, and not a treatment recommendation. Every score is a hypothesis. See [DISCLAIMER.md](DISCLAIMER.md).

## What this model does

Given a molecule's structure (as a SMILES string), it predicts 25 properties describing how that molecule is likely to behave in a body: how fast it is cleared, how much of it is free in blood plasma, whether it blocks certain liver enzymes, how soluble it is, and whether it interacts with the hERG cardiac ion channel. These are collectively called **ADMET** properties — absorption, distribution, metabolism, excretion and toxicity.

This is a fine-tune of **KERMT**, a chemical pretrained model from NVIDIA Digital Biology, trained on a public multitask ADMET dataset.

## Intended use

Research triage only. It is meant to answer "does this molecule look roughly reasonable on known chemistry?" inside the Dr. Good evidence pipeline, where it serves as a **validation layer** — a check that the pipeline behaves sensibly on drugs whose properties are already understood.

## What this model must not be used for

- **It is not a safety claim.** A favourable hERG or CYP prediction is not evidence that a compound is safe in people. An unfavourable one is not evidence of harm.
- **It does not predict brain or spinal fluid penetration.** No endpoint here measures blood-brain barrier or blood-CSF transport. For central nervous system indications, this model is silent on the property that matters most.
- **It is not a substitute for measurement.** Every output is a prediction, and several endpoints are weakly supported (below).
- **It must not be used to make anything more toxic.** Toxicity endpoints exist here to avoid harm, not to optimise for it.

## Training data

- **Source:** *"Datasets for 'Multitask finetuning and acceleration of chemical pretrained models for small molecule drug property prediction'"*, [Figshare DOI 10.6084/m9.figshare.30350548.v2](https://doi.org/10.6084/m9.figshare.30350548.v2), published 2025-10-13.
- **Split:** the dataset's own public cluster split, `fold_0`. Clustered splitting means structurally similar molecules stay on the same side of the split, so the validation score is not inflated by near-duplicates.
- **Size:** 80,900 training molecules, 9,999 validation, 23,213 test.
- The dataset aggregates measurements from a dozen upstream sources; their individual licenses differ and are itemised in [LICENSES.md](LICENSES.md).

## Performance

**Headline validation MAE: 0.38121** at epoch 71. MAE is mean absolute error — the typical size of the miss, in each endpoint's own units. Lower is better. This replaces the previous published checkpoint (v15, epoch 61, validation MAE 0.38305).

Two things to understand about that headline number:

1. It is a **plain unweighted average across the 25 endpoints**, not weighted by how many molecules each endpoint has. Weighted by molecule count instead, the error is **0.3295**, which looks better only because the one very large endpoint (kinetic solubility, 6,916 molecules) happens to be an easy one. The unweighted figure is the more honest summary.
2. It is computed over **11,104 finite molecule-endpoint pairs** — most molecules have measurements for only a few of the 25 properties, so the matrix is sparse.

An independent prediction-only pass over the same validation split reproduced the aggregate as 0.38138 against the 0.38121 recorded during training. The 0.00017 difference is most likely GPU or featurisation nondeterminism; that has not been verified. The per-endpoint table below is from that independent pass.

On the held-out test split (23,213 molecules, 26,523 finite label pairs) the same weights score **0.47559** pair-weighted MAE and **0.45560** endpoint-weighted MAE. The previous published v15 weights scored 0.47759 and 0.45500 on that same test split.

### Per-endpoint validation error

| endpoint | validation MAE | molecules scored | label mean | label std |
|---|---|---|---|---|
| `CL_microsome_human` | 0.305 | 453 | 4.41 | 0.60 |
| `CL_microsome_mouse` | 0.372 | 58 | 4.62 | 0.72 |
| `CL_microsome_rat` | 0.305 | 193 | 4.74 | 0.57 |
| `CL_total_dog` | 0.331 | 20 | 0.82 | 0.55 |
| `CL_total_human` | 0.500 | 51 | 0.54 | 0.89 |
| `CL_total_monkey` | 0.481 | 10 | 1.11 | 0.51 |
| `CL_total_rat` | 0.338 | 25 | 1.47 | 0.57 |
| `CYP2C8_inhibition` | 0.520 | 34 | 3.94 | 0.60 |
| `CYP2C9_inhibition` | 0.436 | 203 | 3.74 | 0.74 |
| `CYP2D6_inhibition` | 0.491 | 227 | 3.65 | 0.82 |
| `CYP3A4_inhibition` | 0.459 | 384 | 3.56 | 0.87 |
| `Dog_fraction_unbound_plasma` | 0.256 | 10 | -0.80 | 0.75 |
| `Human_fraction_unbound_plasma` | 0.307 | 225 | -1.03 | 0.69 |
| `Monkey_fraction_unbound_plasma` | 0.326 | 3 | -0.66 | 0.57 |
| `Rat_fraction_unbound_plasma` | 0.249 | 13 | -0.72 | 0.66 |
| `Papp_Caco2` | 0.379 | 563 | 0.62 | 0.76 |
| `Pgp_human` | 0.404 | 185 | 0.46 | 0.67 |
| `hERG_binding` | 0.453 | 479 | 3.63 | 0.95 |
| `LogD_pH_7.4` | 0.413 | 355 | 2.13 | 1.22 |
| `kinetic_logSaq` | 0.273 | 6916 | -4.39 | 0.73 |
| `thermo_logSaq` | 0.599 | 589 | -3.09 | 1.87 |
| `VDss_dog` | 0.300 | 20 | -0.02 | 0.52 |
| `VDss_human` | 0.326 | 53 | 0.02 | 0.69 |
| `VDss_monkey` | 0.401 | 10 | 0.23 | 0.54 |
| `VDss_rat` | 0.311 | 25 | 0.28 | 0.63 |

Total: 11104 finite molecule-endpoint pairs across 25 endpoints.

### How to read this table, and where it fails

The column that matters is not the MAE on its own — it is the MAE compared against **what you would get by ignoring the molecule entirely and always answering with the dataset average.** That lazy guess is the bar any model has to clear.

- **Clears the bar comfortably:** kinetic solubility (0.273 against a 0.613 lazy guess, over 6,916 molecules — by far the best-supported endpoint here), thermodynamic solubility, LogD, hERG binding, CYP3A4 and CYP2D6 inhibition, and the microsomal clearance endpoints.
- **Fails the bar — do not use these two:**
  - **`CYP2C8_inhibition`** — MAE 0.520 against a 0.459 lazy guess.
  - **`CL_total_monkey`** — MAE 0.481 against a 0.368 lazy guess.
  
  On these the model has learned nothing useful and performs worse than a constant. They are reported for completeness and should be ignored.
- **Statistically too thin to judge:** `Monkey_fraction_unbound_plasma` rests on **three** molecules. `Dog_fraction_unbound_plasma`, `CL_total_dog`, `CL_total_monkey`, `VDss_dog`, `VDss_monkey`, `Rat_fraction_unbound_plasma`, `CL_total_rat` and `VDss_rat` each rest on 10 to 25. Treat their MAEs as indicative at best.

In short: the solubility, lipophilicity and in-vitro endpoints are usable for triage. The in-vivo animal pharmacokinetic endpoints are not well enough supported to lean on.

## Units and direction

Per-endpoint units are documented in [docs/ADMET_LEGEND.md](docs/ADMET_LEGEND.md), taken row by row from the dataset's own README. Two caveats carried forward honestly:

- **Log base is not established in the source.** The dataset writes `log(...)` without specifying base 10 or natural log. The legend marks it as unestablished rather than guessing.
- **The `CL_microsome_*` unit is doubtful.** It is stated as `log(mL/min/kg)`, but label means of 4.41 to 4.74 do not sit plausibly in that unit. This should be resolved against the source publication before anyone relies on the absolute scale. Relative comparisons between molecules are unaffected.
- **Direction is not stated for any endpoint.** Neither the dataset nor the KERMT repo says whether higher or lower is better. The legend notes the usual field convention where one exists, clearly labelled as convention rather than source.

## Files

- `model.pt` — v16 checkpoint, epoch 71. SHA-256 `F316D10ED76C1E802A3D6B74DB32F491A7CCF646358C27EF99C0B952227F4FC7`, 203,288,014 bytes.
- Weights: [huggingface.co/SynapG/dr-good-kermt-admet](https://huggingface.co/SynapG/dr-good-kermt-admet)
- Code and pipeline: [github.com/SynapGarden/Dr.-Good](https://github.com/SynapGarden/Dr.-Good)

## How it was trained

Continued fine-tuning from the preceding local checkpoints at a learning rate of 1e-6, on a single local NVIDIA GPU. Validation error along the published lineage: 0.4063, then 0.40513, then 0.39683, then 0.39627 (v11), then 0.39403 (v12, local), then 0.39069 (v13, previously published), then 0.38880 (v14, local), then 0.38305 (v15, previously published), then 0.38121 (this checkpoint). Training ended because the session was stopped, not because the model had converged.

Inference settings must match training: features `rdkit_2d_normalized_cuik_molmaker`, with `--use_cuikmolmaker_featurization` and `--no_features_scaling`.


### A note on how little compute went into this

This checkpoint is **undertrained, and we are saying so plainly.** It was fine-tuned over a few days on a single consumer GPU (an NVIDIA RTX 4070 Ti Super), in short local sessions rather than on a cluster. It was still improving when we stopped it. We ran out of time and hardware, not out of headroom.

**If you have real compute, this is the obvious place to improve.** A longer run with a better learning-rate schedule, more epochs, and proper hyperparameter search would very likely beat 0.38121, and would especially help the endpoints that currently fail to beat the dataset mean. Treat these weights as a working baseline and a demonstration that the pipeline runs end to end, not as a well-trained model.

## License

The weights are released for **non-commercial research use.** That is not an OSI open-source license, because it restricts commercial use.

The published checkpoint is **v16, epoch 71, validation MAE 0.38121**.

Upstream provider terms, including KERMT's Apache 2.0 and MIT notices and the Figshare dataset licenses in [LICENSES.md](LICENSES.md), apply alongside [POLICY.md](POLICY.md).

Anyone who redistributes these weights must keep attribution, the non-commercial research terms, the upstream provider terms, and the hypothesis disclaimer.

The reasoning, stated plainly: the training data is published under a GPL umbrella, and its subsets carry their own terms — one substantial block (covering all total-clearance, all volume-of-distribution, and most plasma protein binding endpoints) is **CC-BY-NC**, several others are **CC-BY-SA**, the CYP endpoints are **ODbL**, and one Caco-2 source lists no license at all. Whether dataset license terms propagate to a model trained on that data is genuinely unsettled, and nothing in the sources answers it.

So this is a **conservative choice, not legal advice.** Non-commercial research — academic, nonprofit, and individual study — is exactly what it is meant to permit. If you want to use this commercially, do your own diligence on the upstream data terms first.

Code in this repository is Apache 2.0. Full breakdown in [LICENSES.md](LICENSES.md). The research-use and no-warranty notice is in [DISCLAIMER.md](DISCLAIMER.md).

## Acknowledgements

KERMT and its fine-tuning code are from NVIDIA Digital Biology, building on chemprop and cuik-molmaker. The dataset is the work of the Figshare authors cited above and the dozen upstream groups whose measurements it aggregates. See the [README acknowledgements](README.md#acknowledgements) for the full list.

---

*In honor of Cynthia Miller* 🩷💙
