# Licensing

This project uses several different kinds of material. They do not all carry the same license, and they are not all open source. This page says what applies where, and is honest about what is unresolved.

Open source, in the OSI sense, means anyone may use, modify, and redistribute the work for any purpose. Only some of the materials below meet that definition.

## 1. The code in this repository — Apache License 2.0

See [LICENSE](LICENSE) and [NOTICE](NOTICE). The code is open source under Apache License 2.0. Use it, modify it, redistribute it, commercially or not, with attribution.

Apache License 2.0 provides the code **AS IS** and limits liability to the extent applicable law allows. See [DISCLAIMER.md](DISCLAIMER.md).

## 2. Upstream code we build on

- **KERMT** (NVIDIA Digital Biology) — Apache License 2.0, Copyright 2025 NVIDIA Corporation. The KERMT license file also carries MIT notices for:
  - Copyright (c) 2021 Tencent AI Lab
  - Copyright (c) 2020 Wengong Jin, Kyle Swanson *et al.* (chemprop)
- **cuik-molmaker** 0.2 — Apache License 2.0.
- **RDKit** — BSD 3-Clause.
- **requests** — Apache License 2.0.

These upstream code licenses are open-source licenses. Keep their copyright and license notices if you redistribute that code.

## 3. The training data — a GPL umbrella over mixed subsets

The multitask ADMET dataset ([Figshare DOI 10.6084/m9.figshare.30350548.v2](https://doi.org/10.6084/m9.figshare.30350548.v2)) states its overall license as **GPL**, and its own `LICENSE.txt` adds: *"This dataset is released under the GPL license. Data subsets are subject to their original license as specified below."*

Those subsets are not uniform, and they are not all open source:

| Subset | License | Endpoints affected |
|---|---|---|
| Iwata 2022 | **CC-BY-NC** | all `CL_total_*`, all `VDss_*`, dog/monkey/rat plasma protein binding, part of human |
| Sources 1, 4, 6, 7, 8 | **CC-BY-SA** | microsomal clearance, Caco-2 permeability, Pgp, hERG, LogD |
| Source 3 (PubChem) | **ODbL** | the CYP inhibition endpoints |
| Source 9 | ODbL and CC-BY-SA | — |
| Sources 10, 11 | **CC-BY** | solubility |
| Source 12 | MIT | — |
| Source 5 (Falcon-Cano, Caco-2) | **none listed** | part of Caco-2 permeability |

CC-BY-NC is a non-commercial data license. It is not an OSI open-source license.

## 4. The model weights — non-commercial research use

The weights are published at [SynapG/dr-good-kermt-admet](https://huggingface.co/SynapG/dr-good-kermt-admet).

Because a substantial part of the training data is **CC-BY-NC**, commercial use of the resulting weights is ruled out. Several other parts are share-alike, and a GPL umbrella sits over the whole dataset.

**What is unresolved:** whether dataset license terms propagate to a model trained on that data is an open legal question. The sources do not answer it, and neither do we. Releasing the weights for non-commercial research use is a **conservative choice made in good faith, not legal advice.** It is deliberately the most permissive label we were confident was safe.

That weights license is **not** an OSI open-source license, because it restricts commercial use.

Academic, nonprofit and individual research use is exactly what this is intended to allow. If you want to use the weights commercially, do your own diligence on the upstream data terms first.

## 5. The clinical trial data

Records retrieved from [ClinicalTrials.gov](https://clinicaltrials.gov/) are U.S. government public data. Public availability is not the same thing as an open-source software license. Use of those records is subject to the [ClinicalTrials.gov Terms and Conditions](https://clinicaltrials.gov/about-site/terms-conditions).

This repository ships:

- the retrieval code
- a dated snapshot of flattened trial records in `runs/leptomeningeal_2026-10-15/` and `examples/leptomeningeal-2026-10-15/trials/`
- a manifest recording the query, retrieval time, and CSV hash

The snapshot is dated **2026-10-15**. It is a modified extract of ClinicalTrials.gov API v2 records, flattened to CSV. It is not a live copy of the registry. Anyone can regenerate current data from the recorded query. Do not treat the shipped snapshot as current.

In any redistribution of ClinicalTrials.gov data, attribute the source as ClinicalTrials.gov, show the processing or retrieval date, and describe modifications.

## 6. Other public scientific sources

RCSB Protein Data Bank structures, PubChem identifiers, ChEMBL annotations, DailyMed labels, and openFDA records are public scientific sources with their own terms. Citing them, and following those terms, is required. Calling them "open source software" is not accurate.

## 7. NVIDIA hosted APIs

Stage C uses hosted NVIDIA NIM services: MolMIM, DiffDock, and Boltz-2. GenMol is an alternative generator and is not required by the harness. Those services are accessed with an NVIDIA NIM API key from [build.nvidia.com](https://build.nvidia.com/), stored as `NVIDIA_API_KEY`. They are governed by NVIDIA API terms, including the [NVIDIA API Trial Terms of Service](https://assets.ngc.nvidia.com/products/api-catalog/legal/NVIDIA%20API%20Trial%20Terms%20of%20Service.pdf) when a trial key is used.

A hosted API is not the same thing as open-source code in this repository. Confirm that your NVIDIA key and terms allow the use you intend, including any publication of generated molecules or scores.

Upstream provider terms apply alongside [POLICY.md](POLICY.md). If a hosted NVIDIA model returns a safety or policy refusal, that refusal is a hard stop.

## 8. What this page is not

This page is a project license map, not legal advice. See [DISCLAIMER.md](DISCLAIMER.md) for the research-use and no-warranty notice.
