# Dr. Good — find open clinical trials and prepare a care-team note

Dr. Good is a public trial explorer. Type a disease, optionally filter by US ZIP code, review trials that ClinicalTrials.gov lists as open, and prepare a short note for a care team.

That is the whole product. It does not diagnose conditions, recommend treatment, decide eligibility, or run drug-prediction models.

The scientist pipeline, including molecular modelling and the latest trained prediction models, lives in a separate repository: [SynapGarden/Dr.-Good-Research](https://github.com/SynapGarden/Dr.-Good-Research).

Read [DISCLAIMER.md](DISCLAIMER.md) before using any output. Dr. Good is research software. It is not medical advice, not a diagnosis, and not a treatment recommendation.

## Public Space

The public Hugging Face Space is [SynapG/dr-good](https://huggingface.co/spaces/SynapG/dr-good), also available at [synapg-dr-good.hf.space](https://synapg-dr-good.hf.space). The Space source is in [`spaces/dr-good`](spaces/dr-good).

## What it does

1. **Search a disease.** Type a specific condition, choose a suggestion, and press **Search**. Suggestions come from the National Library of Medicine’s MeSH 2027 list, sometimes under a familiar name such as Type 2 diabetes.
2. **Filter by ZIP code.** Enter a US ZIP code to keep trials with a site nearby.
3. **See open trials.** Recruiting trials are listed first. **Show Open Trials** keeps only studies that ClinicalTrials.gov says are looking for participants.
4. **Prepare a care-team note.** Check the recruiting trials you want to ask about. The note uses only those public titles, NCT numbers, statuses, and ClinicalTrials.gov links.

Keep personal health information off this tool. There are no patient forms, medical uploads, or unrestricted clinical searches.

## What this is not

- It does **not** say that a trial is appropriate for any person.
- It does **not** replace reading the ClinicalTrials.gov record.
- It does **not** predict drug properties, docking, or binding.
- It is **not** medical advice, and it is **not** a medical device. See [DISCLAIMER.md](DISCLAIMER.md).

## Quickstart

```bash
pip install -r requirements.txt
python run.py --condition "Diabetes Mellitus, Type 2"
python run.py --condition "Diabetes Mellitus, Type 2" --zip 02139 --open-only
```

On Windows PowerShell:

```powershell
python -m pip install -r requirements.txt
python run.py --condition "Diabetes Mellitus, Type 2" --zip 02139 --open-only
```

No API key is required. ClinicalTrials.gov is free and keyless.

## Where the records come from

- **ClinicalTrials.gov** — no key needed. The [API v2](https://clinicaltrials.gov/data-api/api) is free and keyless. Use of the records is subject to the [ClinicalTrials.gov Terms and Conditions](https://clinicaltrials.gov/about-site/terms-conditions).
- **MeSH 2027** — condition suggestions come from the National Library of Medicine.

## Limitations, honestly

- **Registry status is not a guarantee.** A trial may be open at some sites and closed at others. Confirm with the study contact on the ClinicalTrials.gov record.
- **ZIP filtering is approximate.** Nearby is based on posted site locations and a chosen distance, not travel time or eligibility.
- **Trial registries are incomplete.** Not every study is listed, and posted details can lag.
- **This is not eligibility screening.** The care team decides whether a selected trial might be worth discussing.

## Purpose and guardrails

This project exists to help people find public trial records they can take to a care team. The operating policy is in [POLICY.md](POLICY.md). The official finder refuses pathogen, toxin, and weaponization requests. `python checks.py --repo` and the GitHub guardrail workflow fail if required disclaimers or `POLICY.md` are removed.

## Acknowledgements

- **[ClinicalTrials.gov](https://clinicaltrials.gov/)** and the U.S. National Library of Medicine, for the trial registry and the free, keyless API v2.
- **[MeSH](https://www.nlm.nih.gov/mesh/)**, for the condition catalog.

Above all, thanks to the patients who enrolled in these trials, and the investigators who posted their results.

## License and terms

- **Code** in this repository is open source under Apache License 2.0. See [LICENSE](LICENSE) and [NOTICE](NOTICE).
- **ClinicalTrials.gov records** have their own terms.

Full detail is in [LICENSES.md](LICENSES.md). The research-use and no-warranty notice is in [DISCLAIMER.md](DISCLAIMER.md).

---

*In honor of Cynthia Miller* 🩷💙
