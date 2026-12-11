# Design

This document describes what access-configuration-optimisation does, the rules it follows and how the package is
organised. It is the reference for the code: every pull request that implements or changes a rule cites the section it
follows and updates this document in the same pull request. The plan of work is issue #2 and its sub-issues.

## 1. Purpose

The tool changes **how** an ACCESS model configuration uses the supercomputer (the cores given to each component, the way
each component's domain is split between its cores, the number of output writers) without changing **what** the model
computes. It starts from the configuration as production runs it and delivers two answers, both judged on a full
simulated year against production:

- **Cheapest:** the lowest cost per simulated year among configurations that are not slower than production.
- **Fastest:** the most simulated years per day among configurations whose cost per simulated year is at most 10 % above
  the cheapest answer's.

It should reach them with as few and as short test runs as possible. A good-enough answer is the target, not the global
optimum.

**Out of scope:** settings that change the model's answers (physics, numerics, timesteps, output fields), compiler options,
and checking that a run-time change keeps answers bit-for-bit, which the configuration's own reproducibility tests do.

## 2. Terms

| Term | Meaning |
|---|---|
| Configuration | A model experiment as it is run: its control files, executable, inputs and restart. |
| Production | The configuration as it runs today. Every answer is compared with it. |
| Layout | One choice of every run-time setting of a configuration (cores per component, decompositions, output writers). |
| Campaign | One optimisation of one configuration, with one executable. It has its own state, runs, record and report. |
| Batch | Runs submitted together and compared only with each other, next to a reference run. |
| Batch 0 | Three identical runs of production's configuration, 4 model days each, made before anything else. |
| Reference | The configuration a batch is compared with: the current cheapest answer in the cost phase, the current fastest answer in the speed phase (production's configuration at the start). |
| Ordinary and thermodynamic steps | In ACCESS-OM3 the ocean does extra (thermodynamic) work every few coupling steps, so coupling steps come in two kinds with different costs. |
| Shared side | The cores that run the sea ice, the mediator and the data components, next to the ocean's cores. |
| Points | A difference between two percentages, in percentage points. |
| Service units (SU) | The machine's charge for a job: cores x walltime x a rate per core-hour. |

## 3. A model year

Implemented by "A model year and the two answers" (#3).

Production pays per simulated year, so every answer is judged on one. A year's walltime has three parts:

```
walltime per year = ordinary stepping (including the daily output written inside ordinary days)
                  + events (what output, restarts and the first day of a job cost above an ordinary day)
                  + time outside the run loop (start-up, finalisation, job overhead), median per job, x jobs per year

cost per year     = cores x walltime per year x service units per core-hour
```

Production's own job records give all three parts for production, at no cost (#13). The time outside the run loop is the
median over production's jobs, so that one job with a slow start-up or archive step does not distort the year. A candidate's year is production's
year with two substitutions (#14): its ordinary stepping, without the daily output, is divided by its stepping speed
measured against the reference runs of its batch, and the output saving of the output settings it adopts, measured on
production's baseline, is taken off the events. Savings measured on different configurations are therefore never added
together.

The two answers (#15, #16):

- **Cheapest:** among configurations whose year is not slower than production's, the lowest cost per year. Its cost is its
  final-check measurement when it has one, otherwise its year estimated from its test runs.
- **Fastest:** among configurations whose cost per year is at most 10 % above the cheapest answer's, the most simulated
  years per day. If no configuration is within that limit, the cheapest answer is also the fastest.
- A confirmed answer is kept unless another configuration beats it by more than the noise threshold for one run against
  two; closer configurations are reported as tied with it.
- **Year error:** the largest amount by which an answer's cost per year in its final check came out above what its test
  runs gave (zero if none came out dearer). Configurations without a final check must stay that many points below the
  fastest answer's limit; a configuration with a final check is judged against the limit itself. A cheapest answer whose
  final check is slower than production loses its role, and the next cheapest is taken.

## 4. How a campaign works

```mermaid
flowchart LR
    B0[Batch 0: three identical runs] --> TL[Test length, approved by a person]
    TL --> S[Search space]
    S --> C[Cost phase] --> SP[Speed phase]
    C -->|batch| M[Measure, fit, decide] --> C
    SP -->|batch| M2[Measure, fit, decide] --> SP
    SP --> CF[Confirmation] --> FC[Final check] --> R[Report]
    FC -->|an answer fails: the next answer| CF
```

1. **Batch 0 and the test length** (#4, #18). Three identical runs of production's configuration, 4 model days each, measure
   how much identical runs differ and set how much of every later test run is skipped as warm-up and how long the measured
   part is, always in whole model days (section 5). The campaign then stops until a person approves the result, or sets
   their own values, which are recorded as a change from the rule's.
2. **Search space** (#6). Every valid layout, derived from the configuration's own files through its adapter (section 8),
   with model-specific constraints applied before any run.
3. **Cost phase, then speed phase** (#7). Performance models fitted to the runs so far rank every layout (section 6). Each
   batch runs the few layouts predicted to beat the current answer by more than the threshold, next to a reference run.
   The cost phase looks for the cheapest answer; the speed phase then looks for the fastest within its limit. A later
   measurement that lowers the cheapest answer's cost brings the cost phase back. A phase ends when two batches in a row
   bring no gain above the threshold, or when no layout clears it (#41).
4. **Output settings** (#9). Tested alongside the search, only when production's logs show they can pay back (section 9).
5. **Confirmation** (#55). The answers and production's configuration run in one batch until each has two measured runs.
6. **Final check** (#56). A campaign setting, on by default: each answer runs 4 model days with full output and is compared
   with 4-day runs of production's configuration from the same campaign. A measured result always overrides a prediction.
   An answer that fails is replaced as in section 3: the next answer is confirmed and final-checked, with no person
   needed (#56). With the final check off, the answers are
   reported from the confirmation and marked as not final-checked.
7. **Report** (#57). Every batch and decision in time order, each figure next to its data table and the code that made it.

### 4.1 What a batch holds

| Runs | Rule | Issue |
|---|---|---|
| Reference | Enough that the reference has two measured runs after the batch, and at least one per batch. | #48 |
| Candidates | At most 4. Cost phase: at each job size, the cheapest layout predicted not slower than production, if it beats the cheapest answer by more than the threshold. Speed phase: at each job size, the fastest layout within the fastest answer's limit, if it beats the fastest answer by more than the threshold. Layouts predicted within half the threshold of the best are tied; the tie goes to an explicit MOM6 mask table, then to the largest margin on the shared side, then to the prediction. | #40 |
| Identification run | Speed phase only: for each quantity the fit lists as unidentified, if no candidate lies more than 10 % beyond what has been measured of it, the fastest predicted layout that does, within the fastest answer's limit. May bring a batch to 5. | #40 |
| Untested option | For each answer (production's own configuration excluded; in the cost phase only the cheapest answer), a sea-ice distribution or processor shape never measured, on the answer's core counts and MOM6 layout with the best-predicted CICE blocks for it, if the models put it within the threshold of the answer and the screens keep it. May bring a batch to 6. | #45 |
| Probe | Cost-phase batches with at least one cost candidate: for a component whose time does not fall with its cores (or before 3 configurations are measured), one run 10 % below the fewest cores measured. | #42 |
| Check run | Once per phase: one layout at the best candidate's job size predicted slower by at least the larger of 10 % and twice the threshold, preferably one setting away from it. | #43 |
| Layouts one setting away | A setting, off by default: the confirmation batch also runs the best-predicted unmeasured layouts that change only the CICE blocks or only the MOM6 layout of the fastest answer. | #46 |

A search batch may bring the spent total at most to the budget minus a reserve kept for the confirmation and the final
check (#48).

## 5. Noise, test length and trustworthy runs

Implemented by "Noise, test length and trustworthy runs" (#4).

- **Noise** (#17): the pooled standard deviation of identical runs, as a percentage of their mean. The noise threshold for a
  candidate with one run against a reference with n runs is 2 x noise x sqrt(1 + 1/n).
- **Threshold** used by the search: the larger of the noise threshold and the performance models' leave-one-out error, plus
  the models' recent over-optimism (section 6).
- **Test length** (#18): intervals per model day = 86400 s divided by the thermodynamic timestep. From batch 0: the interval
  scatter after removing the daily pattern of days 2 and 3; the warm-up (1 interval, plus any start-up spike more than 3
  standard errors above the same interval of day 2, or all of day 1 if day 1 differs from day 2 by more than a one-day test
  resolves); the job-to-job difference; and the measured length in whole days, the fewest whose clean intervals reach
  (scatter / job-to-job difference) squared, extended by a day when the window's own error exceeds the resolution, and never
  beyond what batch 0 can check (3 days).
- **Identical runs** (#19) of one configuration agree within the larger of 3 % and ten times the job-to-job difference; a
  slower run counts as disturbed.
- **Disturbed runs** (#20): a production job is disturbed when a component whose time is flat across months costs more than
  20 % above the median; a run that falls short of its prediction by more than the larger of twice the leave-one-out error
  and 3 points beyond the median shortfall of its batch runs once more; a disturbed reference borrows the clean runs of the
  same configuration.
- **One executable per campaign** (#21): runs made with another executable are left out; a new build starts a new campaign.

## 6. Performance models

Implemented by "Performance models and choosing the next batch" (#7).

A coupling step lasts as long as the slower of the ocean and the shared side, plus a remainder. Each component's time is

```
time = a + sum over k of b_k x quantity_k,    a >= 0, b_k >= 0
```

where each quantity is known before any run (#34). A quantity enters only if the measured configurations differ in it by at
least 10 % of its mean, it is not a near copy of a quantity already in (|correlation| < 0.98), and there are more measured
configurations than terms. When there are at least 3 more configurations than terms, terms are then dropped one at a time
while that lowers or keeps the component's own leave-one-out error, keeping at least one; with only one configuration
measured, the time is taken as proportional to the first quantity, with no constant (#37). The models' leave-one-out
error and their recent over-optimism (the median of predicted
minus measured gain over the candidates of the last 3 batches, when there are at least 3, never below zero) enter the
threshold (#38).

From 3 measured configurations on, candidates must lie within the measured range, widened by 10 % on each side, of every
quantity whose effect the models do not give, for components whose measured time does not fall with their cores (#44).

For ACCESS-OM3 the quantities are:

| Side | Component | Quantities |
|---|---|---|
| ocean | MOM6 | cells of the largest block |
| shared | CICE6 | cells of the busiest core, its halo partners, its ice-covered cells (from a monthly sea-ice concentration of production's output) |
| shared | mediator, data components | 1 / tasks on the shared side |

## 7. Who decides what

Implemented by "Running a campaign" (#8).

Every decision above is computed from fixed rules and recorded with the rule and its inputs (#47). No person and no agent
makes these decisions during a campaign. A person:

- sets, before the start: the budget and the reserve, the configuration's expected production years, whether to confirm
  both answers or the fastest only (the cheapest answer is always found, because the fastest answer's limit is measured from
  it), whether to run the final check, whether to add layouts one setting away from the fastest answer, and options such as
  preparing the test restart or a list of nodes to avoid (#51, #36, #52);
- approves the test length after batch 0, or sets their own values (#51);
- may stop a campaign at any time; the next step is then the confirmation, and the stop is recorded with who, when and why
  (#51);
- decides whether to hand an answer to production.

The rules do not change during a campaign. Changing a rule starts a new campaign.

## 8. Model independence

Implemented by "The search space: model adapters, starting with ACCESS-OM3" (#6).

The core never names a model. A model enters through an adapter (#27) that provides:

1. the component tree, its constraints, and how cores are split between components;
2. production's current layout, read from its configuration files;
3. the offline quantities of a layout that each component's time follows;
4. which components run at the same time and which in turn in a coupling step, and the kinds of step;
5. which timers measure each component;
6. how a layout and output settings are written into the configuration;
7. its output settings and their timers;
8. its calendar and the logs that record each simulated day.

The first adapter is ACCESS-OM3. Its rules: jobs fill whole nodes and leave no core idle, with leftover cores going to the
shared side (#29); MOM6 mask tables are made the way om3-scripts makes them (#30); CICE's block assignment is reproduced
(#31); CICE settings whose cores have more than one halo partner per core on other nodes above the fewest at the same core
count and blocks per core are left out (#32), as are sectrobin settings duplicating a roundrobin one at one block per core
(#33).

## 9. Output settings

Implemented by "Output settings" (#9).

Output settings change how output is written, not what is written. A setting is tested only if production's logs bound a
year's output time at no less than 1 % of the year and the test runs pay back within the configuration's expected production
years (#53). It is adopted only if its 4-day runs show the saving and the output files grow by at most 5 %, in at most 3
rounds (#54).

## 10. Reuse of the ACCESS-NRI tools

| Need | Tool |
|---|---|
| Reading and editing configuration files; component trees; enumerating valid layouts; layout constraints | access-config-utils |
| Component timers; the ESMF profile summary | access-profiling |
| Component times for every coupling step, from ESMF traces | esmf-trace |
| Creating and running experiments | access-experiment-generator, access-experiment-runner, payu |

A function those tools do not have yet is written here with a comment naming the tool it could move to, and proposed there.

## 11. Package layout

```
src/access/optimisation/
    accounting.py     a model year from production's job records, and a candidate's year
    objectives.py     the two answers and the year error
    stats.py          noise and thresholds
    validity.py       test length, identical runs, disturbed runs, one executable per campaign
    timemodel.py      fit, leave-one-out error, prediction
    search.py         candidates, probes, check runs, the extrapolation guard
    batches.py        batch plan, reference runs, budget reserve
    io.py             output settings: bound, payback, adoption
    state.py          campaign state and the record of every decision
    measure.py        bridge to access-profiling and esmf-trace
    execute.py        bridge to access-experiment-generator and access-experiment-runner
    campaign.py       one step of a campaign: status or advance
    report.py         the campaign report
    adapters/
        base.py       what an adapter provides (section 8)
        om3.py        ACCESS-OM3
```

Dependencies point one way: the modules from `accounting` to `state` depend only on the standard library, numpy and
pandas, and are tested without a model; `adapters`, `measure` and `execute` connect them to the other ACCESS-NRI tools;
`campaign` ties everything together.

## 12. Evidence and provenance

- A campaign decides only from its own runs and production's logs.
- The package version and git commit are recorded with every decision.
- Each batch's predictions are written to the state before the batch is submitted, so every batch tests the models.
- Every number in the report comes with its data table, its figure and the code that computed it.

## 13. Decisions already made

- The fastest answer may cost at most 10 % more per simulated year than the cheapest answer (section 3).
- The test length is set per campaign from batch 0, three identical 4-day runs, always in whole model days (section 5).
- The cost phase comes first, then the speed phase (section 4).
- Each batch has one reference run once the reference has two measured runs (section 4.1).
- A disturbed run is run again; a disturbed reference borrows the clean runs of the same configuration (section 5).
- There are no switches during a campaign except a recorded stop; other choices are settings fixed at the start
  (section 7).
- The person approving the test length may set their own values, recorded as a change from the rule's (section 4).
- The final check is on by default (section 4).
- Seasonal variation is not handled for now (section 15).
- Layouts one setting away from the fastest answer stay available as a setting, off by default (section 4.1).

## 14. Defaults

| Setting | Default | Section |
|---|---|---|
| Fastest answer's cost limit | 10 % above the cheapest answer's cost per year | 3 |
| Cheapest answer's speed | not slower than production | 3 |
| Batch 0 | 3 identical runs of 4 model days | 4, 5 |
| Reference runs | 1 per batch once the reference has 2 | 4.1 |
| Candidates per batch | 4 (5 with an identification run, 6 with an untested option) | 4.1 |
| Phase end | 2 batches without a gain above the threshold | 4 |
| Noise threshold | 2 standard errors | 5 |
| Over-optimism | median over the last 3 batches, at least 3 candidates | 6 |
| Identical-run limit | the larger of 3 % and 10 x the job-to-job difference | 5 |
| Disturbed production job | a flat component more than 20 % above the median (flat: the jobs within 20 % of the median differ by at most 5 %) | 5 |
| Surprise rerun | the larger of 2 x the leave-one-out error and 3 points beyond the batch's median shortfall | 5 |
| Probe step | 10 % below the fewest cores measured; a component counts as flat above a log-log slope of -0.5 | 4.1 |
| Check run | at least the larger of 10 % and 2 x the threshold slower | 4.1 |
| Extrapolation guard | measured range widened by 10 %, from 3 measured configurations | 6 |
| Off-node halo partners | at most 1.0 per core above the fewest | 8 |
| Output setting worth testing | bound of at least 1 % of a year, and payback | 9 |
| Output file growth | at most 5 % | 9 |
| Output rounds | at most 3 | 9 |
| Final check | on, 4 model days with full output | 4 |
| Slow-node resubmissions (optional, Gadi) | at most 3 | 7 |

## 15. Open questions

1. **Season.** Seasonal variation is not handled for now. Whether and how to measure it is open.
2. **A second model.** Which configuration should be the second adapter, and what timers it provides.
3. **Running experiments.** access-experiment-runner still has to support the run lengths and restarts a campaign needs.
4. **CICE spacecurve.** Reproducing it calls CICE's own Fortran routine; whether to keep that build dependency or leave the
   spacecurve distribution out of the search space.
