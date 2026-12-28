# OpenMRS 100 · Local four-chart replay

28 December 2026. Rebuilt the records with [the dataset translator](https://github.com/pmanko/clinical-fhir-datasets/pull/37) at `2ccf49c`. Reused the saved history and note texts. The four existing sandbox identities let us compare the variants without replacing the eight pilot charts.

| Local chart | Visits | Encounters | Observations | Note texts | Orders |
| --- | ---: | ---: | ---: | ---: | ---: |
| A · Historical | 4 | 4 | 139 | 0 | 0 |
| B · Modernized | 4 | 4 | 127 | 4 | 2 |
| C · Extended | 39 | 94 | 231 | 24 | 26 |
| D · C with patient reports | 39 | 94 | 231 | 24 | 26 |

## What was checked

- Used `scripts/build-sandbox-corpus.py build` with the four separately identified bundles, the local target dictionary and `--overlay --overlay-offset 100000`. The offset applies to this sandbox. Loaded the generated OpenMRS SQL unchanged. No changes to OpenELIS or the shared record service.
- Compared source visit membership, times and encounter types in C and D. Verified order dates and product names, including the 25 mg product where a 50 mg match would have been incorrect. Each long chart had 14 exact inventory matches and 12 names retained as text. All 52 prescriptions retained the recorded dose, units, frequency, route, duration, quantity and refill count. Both charts retained the TB end date of 28 April 2017. A scheduled expiry makes no claim about treatment completion.
- Verified the four summaries and visit views in the browser, including an empty Notes tab for A and the latest notes for B through D. The API returned all 52 texts exactly and all 54 order identifiers. Counts and UUID checksums for other patients stayed unchanged across the eight tables checked.
- The four bundles had zero structural errors and 1,926 warnings with external terminology checks off. Removing D's seven additions reproduced all 322 resources in C. This checks data transfer for one template. Clinical plausibility and other cases remain open.

Local evidence stays outside the repository. This run used the two feature branches directly. No component pins or shared deployments changed.
