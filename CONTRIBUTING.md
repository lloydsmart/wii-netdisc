# Contributing

Wii NetDisc is dormant under [ADR 0017](docs/decisions/0017-strategic-pause.md).
Independent development and hardware qualification are paused. The checks
below remain available for documentation and repository maintenance.
Keep changes focused, explain their purpose and distinguish evidence from proposals.
Follow the [code of conduct](CODE_OF_CONDUCT.md) when participating.

## Branch strategy

The owner selected `develop`/`main` on 17 November 2026, following the disc utility
repositories. Use short-lived `research/`, `docs/`, `chore/` or, once authorised,
`feature/` and `fix/` branches from `develop`. Target ordinary pull requests at
`develop`. Promote reviewed release work to `main` when releases exist.

Bootstrap starts with an explicitly approved, GPG-signed initial commit on `main`.
Create `develop` from that same commit afterwards, and use it for integration.
Creating either branch on GitHub, selecting the default branch and setting
protections are separate actions. Nothing in this document grants standing
authorisation for an agent to commit, push or change settings.

Commits we create locally must be signed with Lloyd Smart's GPG key, including
the initial commit. Verify the signature after creating a commit. GitHub-generated
merge commits and Dependabot commits may use their own verified signatures.
Never fall back to an unsigned commit if signing fails.

Keep commit messages clear and focused. Conventional Commit prefixes are useful,
but no mandatory title checker or DCO requirement has been added.

## Research contributions

Follow [the evidence method](research/README.md). Include pinned source references,
limitations and reproducible observations. Record consequential architecture choices
as proposed [ADRs](docs/decisions/README.md).

The raw conversation archive stays local and ignored until it has been reviewed
for private information, third-party content and relevance. Retain it unchanged.
Publish only independently checked findings and reviewed excerpts with provenance.

Do not contribute disc images, copyrighted game assets, firmware/console dumps,
private keys or credentials. Original project contributions use GPL-3.0-only;
review upstream licences before copying code or bundling dependencies.

## CI and local validation

The **CI** workflow runs on pushes and pull requests for `develop` and `main`,
merge groups, and manual dispatch. Its entry point is
[codeql.yml](.github/workflows/codeql.yml). The CodeQL job keeps the ID
`analyze` in this file to preserve its analysis key. Each selected PC suite
calls [ci.yml](.github/workflows/ci.yml). The Python, C and YAML lint jobs and
the classifier tests share [ci-tools.yml](.github/workflows/ci-tools.yml).

Opening, reopening, synchronizing or editing a PR triggers validation against
its event base. Initial runs share a cancellation group only for the same PR
number, base branch, base SHA, head SHA and tested merge SHA. A retarget or
changed revision gets its own group regardless of scheduling order. Reruns,
pushes and events with incomplete PR identity use the run ID and attempt.

**Select checks**, repository hygiene and the classifier tests run independently
on ordinary events. PR selection unions two immutable comparisons. The first
compares the merge base to the PR head. The second compares the event base to
the checked-out `GITHUB_SHA`, after verifying that its parents are exactly the
event base and head. This includes edits relocated by a target-side rename.
The detector and aggregate each check the event ref and the checked-out commit.
Push `after` and merge-group `head_sha` must equal the tested SHA. Their
comparisons end at that verified commit. For PRs the synthetic commit must
have the event base and head as its two parents. Contradictory identities
fail validation. Once identity is established, missing comparison history,
a new push with a zero base, or an empty comparison selects full validation.
The fallback retains the event's original base and head, including a zero or
unavailable base. For PRs it also retains the target branch and tested merge
range when the merge base cannot be determined.
NUL-delimited Git diffs include deletions and both
sides of renames. File contents identify shell scripts, including extensionless
scripts and sourced fragments with a dialect directive. The summary records
the ranges, suites, languages and reasons.

### Selection matrix

Every PR also runs Dependency Review, including documentation edits and
changes to newly introduced lockfile formats. Mixed changes and files with
several roles take the union of the applicable rows. For example, a Python
workflow helper selects workflow validation and Python lint and analysis. The CodeQL column describes
pushes, merge groups and PRs to `main`. **Every PR to `develop` runs all three
CodeQL languages** to preserve its separate code scanning merge protection.
A failed detector also selects all three analyses. The schedule always selects
all three. Hygiene and classifier test failures still fail the required check.

| Input | Validation beyond the event-wide checks | CodeQL |
| --- | --- | --- |
| `README.md`, `docs/**/*.md`, ordinary `research/**/*.md`, Markdown templates or `.markdownlint-cli2.jsonc` | Markdown | — |
| `research/private-attribution-diagnostics.md`, `research/dip-rebalance-sizing.md` | Markdown and the corresponding local-attribution or rebalance tests, which exercise the runbook commands | — |
| `research/tcp_peer/*.py`, `tests/test_tcp_peer.py` | Python and loopback TCP tests | Python |
| `research/fixture_sim/*.py`, `tests/test_fixture_sim.py` | Python and deterministic simulation tests | Python |
| DIP research drivers in `scripts/` and `tests/test_*dip.py` | Python and DIP suite. The stock/direct/adapter/selector build drivers, rebalance pair, hosted and local attribution and rebalance build entry points, three native harness drivers, `experimental_dip_evidence.py` source pins and `attribution_reproduction.py` object inventory also select C formatting | Python, plus C/C++ for those build inputs |
| `scripts/check-repository.py` | Python and the always-run repository check | Python |
| Python requirements, lockfiles and packaging configuration, or an unmapped Python component | Python and all PC suites | Python |
| `research/experimental_*/` C, headers, assembly and integration patches, `tests/native_*/` C and headers, linker scripts, toolchain inputs or `research/selector-footprint-inventory.json` | C formatting and the DIP suite, including the warning-as-error host builds | C/C++ |
| `scripts/rebalance_local.sh` | Shell, C formatting and DIP tests because the launcher prepares the build inputs. Other shell helpers select shell lint and DIP tests | C/C++ for the launcher and toolchain inputs |
| The five owner-dispatched measurement workflows (stock DIP, experimental DIP, adapter, selector and selector footprint attribution) | actionlint and DIP workflow contract tests, selected by exact repository path | Actions |
| All other workflow YAML definitions, including new reusable workflows | Full PC validation | All |
| Workflow helpers or local `action.yml` / `action.yaml` metadata | actionlint and PC suites for potential consumers, plus the helper's language checks. Action metadata also gets YAML validation | Actions, plus applicable helper languages |
| `.github/codeql/` configuration | YAML | All |
| `.github/ISSUE_TEMPLATE/config.yml`, `.github/dependabot.yml` or general YAML | yamllint | — |
| `ruff.toml`, `.clang-format`, shell, actionlint or yamllint configuration | Corresponding lint gate | — |
| CI workflows, classifier, result verifier, CI lint driver, CI tests or wheel locks, root `GNUmakefile`, `makefile` or `Makefile`, shared editor or Git configuration | Full PC validation | All |
| Other local action implementation files, unknown types, unsupported Git entries, empty or unavailable comparisons | Full PC validation | All |
| CI manual dispatch | Full PC validation | All |
| Weekly schedule, Wednesday 04:23 UTC | Independent full security scan of the default branch | All |

The ADR 0014 EHCI drivers, controller excerpt selector and ordinary regression
tests also select C formatting, C/C++ analysis and the DIP suite. This suite
checks the shared codec, arena, IPC ownership, timing oracle and matched
archive evidence. Set `EHCI_PUBLIC_SOURCE_TAR` to the verified public d2x
tarball to run the byte-exact controller excerpt check offline. The separately
approved PowerPC interoperability run and ARM pair have manual local entry
points. [EHCI runbook](research/experimental_ehci/README.md)

The DIP suite includes synthetic stock, direct, native, adapter, selector,
attribution, local-attribution and rebalance tests. It subsumes both runbook
suites when changes overlap. New top-level `tests/test_*.py` outside the named
groups run through `test-other`. The selector fixture retrieves public d2x
revision `33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7` and verifies the archive
digest. `SELECTOR_SOURCE_TAR` can point to a previously verified public archive.
The full DIP suite has a 300-second deadline within its eight-minute CI job.
Native builds use Linux i386 processes and the checked-in GCC flags. ARM
measurements retain their separate dispatch and owner approval procedures.
[Selector fixture inputs](research/experimental_selector/README.md#native-validation)

### Run checks locally

Use a Linux x86-64 checkout with the formatting baseline commit available,
CPython 3.12, Git, Make, GCC with the i386 process ABI, GNU timeout and loopback.
Run from the repository root. The wheel lock covers this interpreter and platform.
It includes the hash-pinned PyYAML parser used by the workflow wiring tests.
Git 2.38 or later supplies `merge-tree --write-tree` for the rename fixture.

```sh
python3 -m venv .tools/ci
. .tools/ci/bin/activate
python3 -m pip install --only-binary=:all: --require-hashes -r .github/ci/requirements.txt
```

Install ShellCheck 0.9.0 and shfmt 3.8.0. On Ubuntu 24.04, `make shell-tools`
installs the exact Noble packages. Install markdownlint-cli2 0.24.2 with
`npm install --global markdownlint-cli2@0.24.2` on Node 24. Put the matching
actionlint 1.7.12 binary on PATH with ShellCheck available. For the release
binary, verify the archive checksum before extraction. Hosted CI uses the
SHA-pinned Markdown action and digest-pinned actionlint image with its bundled
ShellCheck. [actionlint releases](https://github.com/rhysd/actionlint/releases/tag/v1.7.12)

```sh
make check
make lint-markdown lint-python lint-c lint-shell lint-actions lint-yaml
make test-ci test-tcp test-fixture test-dip
```

`make check` runs hygiene, lint and all PC suites. Use a named target for
shorter feedback. The Python hygiene check includes visible untracked files
and verifies the licence, JSON, text hygiene, local Markdown links and excluded
payloads. Ruff 0.14.6 checks Pyflakes and syntax rules across first-party
Python. Ruff and clang-format 18.1.8 check complete new files. For files present
at `0a696e265a2de63f12d54835e8dab797ec9c9808`, they check all surviving added
or edited lines relative to that fixed baseline on every applicable run.
This preserves legacy formatting and byte-pinned experimental inputs. A
shallow local clone must fetch that commit before running those targets.

ShellCheck and shfmt use the shebang, shellcheck directive or filename dialect.
yamllint 1.37.1 covers general configuration and action metadata, including
unreferenced local actions. actionlint checks workflow syntax,
expressions, matrices, local action metadata at call sites and inline shell.
Its composite-action step coverage is limited. Keep shell logic for future
composites in first-party scripts to give it the standalone shell gate.
[Supported actionlint checks](https://github.com/rhysd/actionlint/blob/v1.7.12/docs/checks.md)

### Security, enforcement and diagnosis

CodeQL runs whole-language `security-extended` analyses with `build-mode: none`
and the existing `/language:actions`, `/language:python` and `/language:c-cpp`
categories. Skipping a language makes no SARIF upload for it. The weekly run
refreshes every category independently of the change classifier. The C/C++
extractor infers includes and macros. Assembly, the patch applied in scratch
and target-only data flows through missing IOS headers need separate review.
The host fixture compiles supported paths with `-Wall -Werror`. A generic
clang-tidy invocation lacks a representative target compilation database.
[CodeQL workflow configuration](https://docs.github.com/en/code-security/reference/code-scanning/workflow-configuration-options)
· [Compiled-language coverage](https://docs.github.com/en/code-security/how-tos/find-and-fix-code-vulnerabilities/manage-your-configuration/codeql-for-compiled-languages)

`Repository checks` is the stable required GitHub Actions check on both branches.
Every fixed lint job and PC suite is a direct dependency with an individual
conclusion. The gate checks the complete dependency set against the plan.
Every selected job must succeed and every inapplicable job must be skipped.
The gate also verifies the current open PR's base branch, base SHA and head
SHA just before passing. A retarget or changed revision invalidates the old
run, including a later rerun of that event.

The aggregate replays the shared classifier using its own full-history checkout
and event payload. The detector must report the same event, ref, tested SHA,
original event endpoints, comparison ranges, selection strategy and selected
checks. Both jobs determine whether
`test-other` applies from the tested Git tree. The classifier regression suite
uses full history to reproduce the revision mismatch and fallback identity cases.

The gate reads the jobs for the current workflow attempt, including on
documentation-only runs. It requires one record for each expected job name.
The inventory is tested against the caller and both reusable workflows. The
run ID, revision, attempt, job IDs and check-run URLs must agree. The planner
must have succeeded in this attempt and the listing must contain the aggregate's
own in-progress check. Each selected job must have exactly one completed,
successful record for each of its named validation steps. Optional setup and
cleanup may be skipped. Unselected jobs must be recorded as skipped.

Each selected CodeQL language requires successful initialization, analysis/upload
and receipt production. The receipt step requires the analysis action's
nonblank `sarif-id` before it emits the attempt number and check-run ID. The
aggregate matches the receipt to its unique job. The ID is evidence of an
accepted Code Scanning upload. The pinned action handles its own processing
wait. Only the aggregate uses `actions: read` for the jobs API and
`pull-requests: read` for the final live PR check.
[Pinned CodeQL upload handling](https://github.com/github/codeql-action/blob/915412ff23e8b7659517e607487dbeae018f2934/src/analyze-action.ts#L332-L359)

Use GitHub's **Re-run all jobs** option when a rerun needs evidence from a
previous attempt. A complete rerun applies the same change selection and
produces fresh evidence for each selected check.
[Workflow jobs API](https://docs.github.com/en/rest/actions/workflow-jobs) ·
[GitHub rerun semantics](https://docs.github.com/en/actions/how-tos/manage-workflow-runs/re-run-workflows-and-jobs)

The observed `develop` ruleset independently requires CodeQL at
errors and high-or-higher security severity. Retain full PR scans there until
the owner verifies category handling under an equivalent rule. Existing
required-check names and app bindings can stay in place. After an authorised
PR, inspect the merge box, actual check source, CodeQL categories and analyses
before considering any settings migration. The inspected rulesets contained
no merge queue. [GitHub code scanning merge protection](https://docs.github.com/en/code-security/concepts/code-scanning/merge-protection)

Versioned action comments accompany full commit pins. Dependabot checks
Actions and the CI-only pip lock weekly on `develop`. Dependency Review uses
its pinned vulnerability policy on every PR with a contents-read token. The public repository
has a dependency graph, native secret scanning, push protection, Dependabot alerts
and security updates enabled. CodeQL default setup is unconfigured. Only the
analysis job requests `security-events: write`. Checkouts discard credentials.
Only protected-branch pushes enable setup-python's pip download cache for the
locked lint environment. The cache key includes the runner OS and architecture,
Linux distribution, Python version, package manager and lock digest. Fresh
virtual environments install hash-checked wheels. Review the actionlint image
digest and Noble package pins when updating those tools.
PC fixtures and ARM build outputs have no shared build cache.

To diagnose routing, open **Select checks** and compare its SHAs, suites, and
fallback reason with the event. For a local push comparison on `develop`, use
the original full base SHA and the currently checked-out commit.

```sh
python3 -B -c 'from scripts.ci_changes import plan; import sys; base, head, ref = sys.argv[1:]; print(plan("push", dict(before=base, after=head, ref=ref), head, ref))' BASE_SHA "$(git rev-parse HEAD)" refs/heads/develop
```

To add a component, map its source, build inputs, configuration and consumers in
[scripts/ci_changes.py](scripts/ci_changes.py), add positive and negative cases
in [tests/test_ci.py](tests/test_ci.py) and [the gate tests](tests/test_ci_gate.py),
wire its Make target and direct job dependency, and update
this matrix. Include new CodeQL languages in the weekly matrix and preserve
distinct analysis categories. Review changes to tool versions together with the
lock hashes, runner compatibility and formatter results.

## Questions and reports

Use the [issue chooser](https://github.com/lloydsmart/wii-netdisc/issues/new/choose)
for research questions or findings and documentation problems. Check existing
issues first and include the relevant file, commit or source reference. A blank
issue is available for other repository questions or suggestions.

Report suspected vulnerabilities privately using [SECURITY.md](SECURITY.md).
For conduct concerns, use the private contact in the
[code of conduct](CODE_OF_CONDUCT.md). Keep sensitive information out of public
issues and pull requests.
