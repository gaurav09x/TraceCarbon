# Launch and Outreach Kit

TraceCarbon's code and documentation do not create adoption by themselves. This page is a
factual kit for introducing it to developers, platform teams and green-software
practitioners without overstating what it does.

## Facts to use (and facts to avoid)

**Say:**

* TraceCarbon connects OpenTelemetry traces with energy and carbon observations, keeps
  measurement provenance explicit, allocates by a named policy, and produces SCI drafts
  from inputs you can inspect.
* It is local-first: SQLite, a Python package, a REST/OTLP API and a React UI.
* Six importer adapters are implemented: CodeCarbon, PowerJoular, Kepler Prometheus
  snapshots (including a one-shot fetcher), Scaphandre Prometheus snapshots and JSON
  exports (including a one-shot fetcher), Green Metrics Tool v5.0 runtime energy exports,
  and a generic JSON shape. Spanergy is listed as planned, not implemented.
* Real-tool validation has been done against CodeCarbon 3.3.3, PowerJoular 2.0.0 and a
  real Prometheus 3.17.0 serving synthetic test series.
* Every value carries an evidence class (`measured`, `estimated`, `synthetic`), source,
  unit, time window, method, quality and limitations. Missing SCI inputs return
  `incomplete` instead of zero.
* `tracecarbon-otel` 0.3.0 is published on PyPI with the web UI bundled in the wheel, and
  the container image is published to GHCR. The 0.3.0 release adds the archived
  allocation-run panel with surviving-history shares, the Green Metrics Tool v5.0 runtime
  energy adapter, `tracecarbon sci export`, `tracecarbon allocate --dry-run`, trace and
  measurement filters, and the trial report sheet.

**Do not say:**

* "ISO/IEC 21031 certified", "GSF compliant" or "audited". TraceCarbon produces evidence
  and calculations; it is not a certification.
* "Measures the energy of every request" or "exact per-request carbon". It allocates
  observed energy by an explicit policy.
* "Validated against live Kepler and Scaphandre exporters" until that has actually been
  run on Linux hardware with RAPL/powercap and BTF and the result is recorded in
  `docs/PROJECT_STATUS.md`. Today those two live paths are blocked on the WSL2 build host.
* Numbers of users, stars, savings or testimonials that do not exist. Replace the placeholders
  below with measured values right before posting.

## One-line and short pitch

**One line:** OpenTelemetry tells you which request was slow; TraceCarbon shows the
evidence for how much energy it used and what SCI draft follows.

**30 seconds:** TraceCarbon is an open-source evidence ledger between OpenTelemetry traces
and energy measurements. It ingests OTLP traces and outputs from CodeCarbon, PowerJoular,
Kepler and Scaphandre, correlates them by identity and time, allocates energy shares with
a versioned policy, and calculates SCI drafts only from declared inputs. Every number
shows its source, window, method and limitations. It is Apache-2.0, local-first, and
ships as a Python wheel with the UI included or as a container image.

## Channels and what to post

Post in a small number of places where the audience already discusses observability,
Kubernetes, platform engineering or green software. Do not cross-post identical text
everywhere in the same hour, and do not post in communities that forbid project
promotion without checking their rules first.

| Channel | What fits | Notes |
|---|---|---|
| GitHub Discussions (this repo) | "Introduce yourself", usage questions, design debates | Enable Discussions and seed one welcome thread |
| GSF community Slack | SCI method questions, tooling feedback | Share the standards caveats openly; ask for critique, not applause |
| OpenTelemetry / CNCF Slack | Collector, semantic conventions, trace-to-energy correlation feedback | Frame it as complementary to OTel SDKs/Collector, not a replacement |
| Hacker News (`Show HN`) | A technical launch with a candid limitations section | Link the repository or landing page; answer criticism with evidence |
| Reddit (green software, DevOps, Kubernetes, observability communities) | A focused question or write-up | Read each community's self-promotion rules first |
| LinkedIn / X / Mastodon | Short post plus one screenshot or the landing page | Lead with the problem and the evidence gap; link the release |
| Awesome lists / GSF tool listings | A PR or submission after the release is stable | Only where the list accepts new tools; follow its contribution guide |
| Local meetups and university courses | A 10-minute demo and a small contribution task | Best source of first real users and feedback |

## Draft: Show HN

**Title:** Show HN: TraceCarbon - OTel traces to transparent SCI drafts (Apache-2.0)

**Body:**

> I kept seeing two separate conversations: observability teams can show which request
> was slow, and energy teams can show host or container consumption, but connecting the
> two usually ends in an unexplained per-request number.
>
> TraceCarbon is a local-first evidence ledger between those layers. It accepts OTLP
> traces from any SDK or Collector, imports observations from CodeCarbon, PowerJoular,
> Kepler, Scaphandre or a generic JSON shape, correlates them by container/pod/host/service
> identity and time window, allocates energy with a versioned policy, and calculates SCI
> drafts only from declared inputs.
>
> What is different is what it refuses to do: a CodeCarbon estimate is labelled
> `estimated`, allocation shares are labelled `allocated`, missing SCI inputs return
> `incomplete`, and every value carries its source, window, method, quality and
> limitations. It does not claim ISO/IEC 21031 certification.
>
> The repository has a deterministic synthetic demo, a Docker Compose stack with a real
> OpenTelemetry Collector, 370+ Python tests and a React UI. The v0.3.0 wheel bundles the
> UI, it is on PyPI as `tracecarbon-otel`, and the container image is on GHCR.
>
> Known gaps: live Kepler/Scaphandre validation on Linux RAPL/powercap hardware is still
> open (my WSL2 host cannot run them), per-process Scaphandre power is an estimate, and
> GPU/network/embodied energy are not modelled. I would especially value feedback from
> people running Kepler or Scaphandre in production and from anyone who has tried to
> draft an SCI report from real telemetry.
>
> Repo: https://github.com/gaurav09x/TraceCarbon
> Release: https://github.com/gaurav09x/TraceCarbon/releases/tag/v0.3.0

## Draft: short social post

> OpenTelemetry tells you which request was slow. It does not tell you what evidence
> supports a per-request energy or carbon number.
>
> TraceCarbon v0.3.0 is out: ingest OTLP traces + CodeCarbon/PowerJoular/Kepler/Scaphandre/Green Metrics Tool
> measurements, correlate by identity and time, allocate with a named policy, and calculate
> SCI drafts that show their inputs and limitations.
>
> Apache-2.0, local-first, on PyPI as `tracecarbon-otel` with the UI bundled in the
> wheel, container image on GHCR.
> https://github.com/gaurav09x/TraceCarbon
>
> Not a certification and not a measurement device; it is the evidence layer between the
> tools you already run.

## Draft: technical write-up outline

Title: **How to turn OpenTelemetry traces into defensible SCI drafts without inventing numbers**

1. The gap: request latency and host energy live in different tools and different
   vocabularies.
2. Five layers that must not be collapsed: raw measurement, derived metric, correlation,
   allocation, SCI result.
3. Identity and time: why container > pod > host > service and refusing ambiguous matches
   matters.
4. Allocation policies and conservation: allocated shares + explicit unattributed energy
   equal the observation.
5. Incomplete SCI is a feature: missing inputs return `incomplete` with `missing_inputs`.
6. What was verified, what was not (link `docs/PROJECT_STATUS.md`), and what is needed from
   real Linux hosts running Kepler/Scaphandre.
7. How to try it in five minutes and where contributions are useful.

Publish this on the project's docs site, dev.to, Hashnode or a personal blog. Link the
release, not a signup form.

## Contributor funnel

1. Pin a small set of real, well-scoped issues with the `good first issue` or
   `help wanted` label. Each issue should name the files, the expected tests and the
   acceptance check.
2. Label one or two anchor issues for experienced contributors (live exporter validation,
   web UI for allocation run history, cross-run time-series export).
3. Keep `CONTRIBUTING.md`, `docs/DEVELOPMENT.md` and `docs/RELEASE.md` accurate. A new
   contributor should be able to open a pull request without asking how to run the tests.
4. Reply to every issue and discussion, even when the answer is "not planned; here is
   why". Linking to the decision record is better than silence.
5. Ask two or three practitioners for a short trial. Record their environment and
   feedback in an issue; do not turn them into testimonials without permission.
6. After launch, publish a short "what we learned / what changed" follow-up. That is more
   credible than repeating the launch post.

## Launch checklist

- [x] Release tag and assets are live; PyPI package installs; GHCR image pulls anonymously.
- [x] README install command points to the current release tag.
- [x] Landing page loads at <https://gaurav09x.github.io/TraceCarbon/>.
- [x] GitHub Discussions is enabled and the issue chooser links work.
- [x] At least three starter issues are open with scope and acceptance checks.
- [x] The release notes state what was verified and what was not.
- [ ] A short demo or a screenshot is attached to the post.
- [x] The same post is not submitted to five communities in the same hour.
- [x] Feedback is tracked in issues; no private data is pasted into public threads.

## First launch execution (2027-01-01)

The repository-level launch post is GitHub Discussion
[#20: "TraceCarbon 0.2.0 is on PyPI: OTel traces to transparent SCI drafts"](https://github.com/gaurav09x/TraceCarbon/discussions/20),
published in the Announcements category. It links the PyPI package, quick-start, verified
and unverified scope, and asks for POSIX shell reports, sanitized Kepler/Scaphandre samples
and SCI input feedback. No external community (HN, Reddit, Slack, social) was posted from
this environment because no project account or community-specific posting permission was
available; the drafts above remain ready for a maintainer to post after checking each
community's rules.

## What to measure

Watch progression, not applause: wheel downloads from GitHub releases and PyPI,
container pulls, unique repository visitors, stars/forks, opened discussions and issues,
and most importantly whether strangers complete a trial and report what broke. Update this
page's placeholders only with real observations.

## Feedback inventory (observed 2027-01-02)

Read through the GitHub REST API for `gaurav09x/TraceCarbon` on 2027-01-02. These are
raw observations, not an adoption claim.

| Signal | Observed | Reading |
|---|---|---|
| GitHub stars | 1 | No organic star growth yet |
| Forks | 12 | Almost all from contributor/fork-and-PR activity, not downstream use |
| Contributors | 14 (maintainer 67 commits; 13 external accounts, mostly 1-12 commits) | The contributor funnel is working; external accounts are opening small scoped PRs |
| Open issues | 8 (#16 live validation, #71 Spanergy adapter; #77, #85-#89 contributor tasks) | Starter queue refreshed with backup docs, archived-run CSV download, WebKit coverage, trace CSV export and request IDs in errors |
| Discussions | 2 (#18 welcome, #20 0.2.0 launch), **0 comments** | No external replies or trial reports yet |
| Repository traffic (14-day window) | 172 views / 16 unique visitors; 1,145 clones / 227 unique cloners | Clones are dominated by CI/contributors, not users |
| GitHub release asset downloads | v0.3.0: 0 (wheel, sdist, web bundle) at observation; v0.2.1: 3; v0.2.0: 2; v0.1.0: 3 | Tiny; do not present as adoption |
| PyPI downloads | not measured (no PyPI download statistics source consulted) | Leave unclaimed |
| External trial reports | none received | The feedback gap is still open |
| Pull requests | #81–#84 closed on 2027-01-02; #82 (backup CLI), #83 (allocation-conservation tests) and #84 (deployment guide) merged, #81 closed as a duplicate | Contributor interest exists, but merged code is not adoption |
| External community posts (HN/Reddit/social) | none executed (no project accounts/permissions) | Drafts in this file remain unposted |

**Triage:** every number above is consistent with contributor activity and automated
traffic, not external usage. The most valuable next feedback is a real trial report or a
sanitized live Kepler/Scaphandre capture on Linux hardware (issue #16). Until one exists,
do not describe the project as adopted, validated on live hardware, or used in production.
The trial capture sheet is in [TRIAL.md](TRIAL.md).

## Why no external post has been made yet

The remaining gap-2 work is not code: it needs a maintainer-controlled account in each
community and a careful read of that community's self-promotion rules. The drafts above
were written for that step and have not been submitted anywhere. When a post is made,
record the URL, date, channel and the first substantive replies here before citing it.

In-repo steps already done to lower the cost of a first trial:

* a single 15-minute synthetic trial path in [TRIAL.md](TRIAL.md), with the published
  `tracecarbon-otel[api,demo]==0.3.0` install;
* a **Trial report** issue template and a report sheet;
* a `Run a 15-minute trial` button on the landing page and README link;
* a plain statement of what the project can and cannot claim in this file.

To capture a trial report, point the tester at the issue template, ask for the exact
version/install path/commands and the sanitized output, and record the report (including
failures) in the feedback inventory above. Do not convert downloads, clones or CI runs
into adoption numbers.
