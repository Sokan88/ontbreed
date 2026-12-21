# CI workflows (WP12)

Four GitHub Actions files live here. They are copied into `.github/workflows/`
by `python scripts/install_ci_workflows.py`.

| file | runs | scope |
|---|---|---|
| `windows-clean-install.yml` | `npm pack` → extract → no-DB selfcheck → Europe PMC OA JATS install → selfcheck with DB → software parity | software installability; one OA literature resource only |
| `functional-parity.yml` | two independent DBs from the same OA XML with the same resource version → canonical parity + 45 passage locators | software + literature data; **GDR QTL/Action parity NOT_TESTED in cloud** |
| `resource-build.yml` | v1 install → v2 install → rollback to v1 → tampered-source rejection | staging/validation/activation/rollback/sha guard |
| `release-validation.yml` | `npm pack` → extract → baseline/151/19/14/private-path/artifact scan → software parity | package identity and release gate |

## Why the cloud scope is narrower

The GDR QTL, GDDH13, KEGG and full literature DBs are **not uploaded** to
GitHub Actions. Their licence/permission review is not complete. Cloud only
downloads the Europe PMC OA `PMC10059968` JATS article. Full GDR QTL/Action
parity is run locally on independently built `envA`/`envB` databases and is
reported separately; it is not a cloud result.

## Token requirement

A token whose OAuth/PAT scopes include **`workflow`** can push
`.github/workflows/*` directly. This repository's helper token only has `repo`.
On 2026-12-11 the four files were pushed with a temporary **write deploy key**
(SSH over `ssh.github.com:443`), then the deploy key was deleted. All four
workflows ran on `windows-latest` and completed successfully:

- windows-clean-install: `48764581664`
- functional-parity: `48763566837`
- resource-build: `48763566842`
- release-validation: `48763566770`

The first clean-install attempts failed only because PowerShell treated
`clean_install_check.py`'s intended `PASS_NO_DATA` exit code 2 as a step failure;
the workflow now captures the process exit code with `Start-Process` and accepts
0/2. The successful run (run 48764581664) is the evidence used for the clean
Windows runner installation test.

Do not add a "pass" badge, a green check mark, or a claim that the Windows
Sandbox GUI test is complete. Sandbox host/GUI remains blocked on the Windows 11
Home developer machine (A59); the cloud runner proves installation, not the
Sandbox UI interaction.
