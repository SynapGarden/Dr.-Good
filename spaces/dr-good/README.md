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
short_description: Find open trials and prepare a care-team note. Not medical advice.
---

![Dr. Good](logo.png)

# Dr. Good

**Start with a condition.** Type a specific disease name, choose a suggestion, and press **Search**. Suggestions come from the National Library of Medicine’s [MeSH 2027](https://www.nlm.nih.gov/databases/download/mesh.html), sometimes displayed under a familiar name like **Type 2 diabetes**. The page filters suggestions in the browser. The Space receives the selected public term, not what you type while searching.

**Search** opens the matching ClinicalTrials.gov listings without an API key or a model. Recruiting trials are listed first. **Show Open Trials** shows only studies listed as looking for participants. Enter a US ZIP code to keep trials with a site nearby. Use the page numbers under the listings to browse more results. Each listing links to the official study record for eligibility rules, locations, and any contact details the study has posted.

If the registry lists recruiting trials, check the studies you want to ask about, then choose **Prepare a note for my care team**. The note uses only those public trial titles, NCT numbers, statuses, and ClinicalTrials.gov links. It does not include a name or other personal health information, and it does not say that a trial is appropriate.

Keep personal health information off this public Space. There are no patient forms, medical uploads, or unrestricted clinical searches. The Space lists public trial records and helps prepare a short note for a care team. It does not diagnose conditions, interpret test results, recommend treatment, or run drug-prediction models.

See `DISCLAIMER.md` and `POLICY.md`.
