# OntBreeding — reviewer quick start (5B.3-R1 candidate)

OntBreeding uses the existing DeepSeek Harness Agent runtime. The implemented T01 task screens actual source-scoped phenotypic observations and conditionally checks genotype source labels. The ontology enforces species, measurement scope, source identity boundaries and permitted operations. The real-data authenticated plugin route was exercised in 5B.2-LIVE; the real model/provider and live native preset isolation are not yet certified. Do not describe exact labels as biological identity, or literal thresholds as parent suitability. No automatic genetic effect, causal claim, or scientific approval is asserted.

## Offline reviewer demonstration

From the candidate root, with Python 3.11+:

```sh
python scripts/rc29_b5b3r1_reviewer_demo.py
```

This calls the actual production screening and cycle algorithms using explicitly synthetic observations, a fixture roster and a fixture proposal. It does not read private data, decode a real genotype matrix, call a provider or assert scientific results. At threshold 15, DEMO_B qualifies and the fixture lookup branch runs; at 20, there is no candidate and the lookup branch is skipped. This is a reproducible algorithm demo, not evidence of an end-to-end real model run.

## Real application

Run the original DSH plugin in an isolated profile using the installation documentation and existing lawful local assets and reviewed grants. Local task mode works independently of the public research model. Public research additionally requires an actual native scoped preset mounting `public_research_tools`, a reviewed provider/session, and a live isolation check. Use existing 5B.3 setup documentation; R1 installs native restriction and guard directly inside the scoped component. Do not mount the component globally. The fixed Europe PMC endpoint can be checked without a model:

```sh
node scripts/rc29_b5b3_public_smoke.mjs
```

This is a real public metadata network check only; it is not evidence of live native model isolation or semantic support. Failure is reported honestly. No private data is sent.

## Scientific and distribution boundaries

Private databases, historical display assets, third-party full text and material records, grants, provider secrets, frozen evaluation items and private results are not a distributable demonstration dataset. Keep them local; obtain appropriate rights and use the existing import/build instructions. The repository's software license does not relicense third-party data. A source review export that excludes those assets is not a standalone complete local research installation. For a complete installation on the reviewer's computer, independently establish asset rights and setup, or demonstrate the licensed full application locally. Do not publish or claim a scientific production release while release gates remain blocked.
