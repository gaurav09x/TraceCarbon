# Glossary

Plain-language definitions of the terms used across the TraceCarbon docs.
Each entry notes whether the term is a **measurement** (observed or
recorded input), a **model** (an assumption or rule used to interpret
inputs), or a **derived result** (computed from measurements and a
model). See [Measurement and Attribution](MEASUREMENT_AND_ATTRIBUTION.md)
and the [Data Model](DATA_MODEL.md) for the full details.

## Observation

A single recorded piece of evidence about energy use, such as a meter
reading, a counter sample, or an imported record, together with its
source and timestamp. Observations are the raw inputs to TraceCarbon;
they are not edited after the fact. *Kind: measurement.*

## Evidence class

A label on an observation describing how that observation was obtained,
for example whether it was directly measured, estimated by a provider,
or derived from another signal. It describes the observation itself and
tells a reader how much trust to place in it. *Kind: label describing
an observation.*

## Quality grade

A label on an observation describing how complete and reliable that
observation is, based on checks such as missing fields, stale
timestamps, or inconsistent units. A lower grade flags an observation
that should be treated with caution. *Kind: label describing an
observation.*

## Correlation

The step of matching observations to the workload, service, or time
window they belong to, for example by timestamp, host, or labels.
Correlation decides which inputs are grouped together before any
numbers are computed. *Kind: model.*

## Allocation

Splitting a shared total, such as a host's energy use, between the
workloads that shared it, using a declared rule (for example by CPU
time share). Allocation is how a measured total becomes a per-workload
figure. *Kind: model, producing a derived result.*

## Unattributed energy

The portion of a measured total that could not be assigned to any
workload during correlation and allocation. It is reported explicitly
rather than silently dropped or spread across workloads, so totals
still add up. *Kind: derived result.*

## Conservation ratio

The share of energy that was allocated, shown to users as **Coverage**:
allocated / (allocated + unattributed). A value of 1 means all of the
energy was allocated to a workload and none was left unattributed;
lower values mean a larger unattributed share. *Kind: derived result.*

## Policy

The allocation rule and its parameters: which rule is used to split a
shared total between workloads, and the settings that rule takes.
Recording the policy makes an allocation reproducible. *Kind: model.*

## Archived run

A saved record of one complete TraceCarbon calculation, including its
inputs, policy, and outputs, kept so the result can be inspected or
reproduced later. *Kind: derived result (stored record).*

## SCI report

A report of Software Carbon Intensity following the methodology in
[SCI Methodology](SCI_METHODOLOGY.md): operational emissions from
energy and carbon intensity, plus embodied emissions, divided by a
functional unit. SCI is a rate (for example gCO2e per request), not a
total footprint. *Kind: derived result.*

## Report hash

A cryptographic hash computed over a report's contents. If any part of
the report changes, the hash changes, so it can be used to verify that
an archived report is the one that was originally produced.
*Kind: derived result.*
