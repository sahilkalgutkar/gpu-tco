# gpu-tco

What it costs to own and run a data-center GPU for an hour someone pays for, built only from
public sources and checked before every release.

[![ci](https://github.com/sahilkalgutkar/gpu-tco/actions/workflows/ci.yml/badge.svg)](https://github.com/sahilkalgutkar/gpu-tco/actions/workflows/ci.yml)
[![pages](https://github.com/sahilkalgutkar/gpu-tco/actions/workflows/pages.yml/badge.svg)](https://github.com/sahilkalgutkar/gpu-tco/actions/workflows/pages.yml)

**Dashboard: [sahilkalgutkar.github.io/gpu-tco](https://sahilkalgutkar.github.io/gpu-tco/)**

GPU rental prices are public. What the GPUs cost the cloud that rents them out is not. This
model works it out from the parts that are public: server prices, power draw, electricity,
colocation rent, interest rates and depreciation schedules. Every input links to where it
came from and says how far to trust it.

Cost models usually go wrong quietly. Someone types a price in cents instead of dollars, an
8-GPU server becomes 80 GPUs, a per-instance price gets read as per-GPU, or a number changes
between versions and nobody writes down why. The result still looks like a plausible number.
So most of this repo is checks: a release is only published after it passes them, and a
warning only ships with a written reason next to it.

- **`gputco`**, a Python CLI that loads the inputs, runs the model and its checks, and
  publishes versioned releases.
- **A dashboard** (Next.js, static) that shows the published release and recomputes every
  number in the browser when you move an assumption.
- **Releases** in [`releases/`](releases/), each one diffed against the previous release, so
  every change in the output traces back to a documented change in the inputs.

## Release 2026.12.0

Data as of 1 December 2026. Cost per sold GPU-hour at 85% utilization, a 6-year life and an
8.53% cost of capital:

| System | Capex per GPU | Per GPU-hour | Capital | Power | Colocation | Support |
|---|---:|---:|---:|---:|---:|---:|
| HGX H100 8-GPU server | $28,031 | **$1.51** | $0.83 | $0.17 | $0.40 | $0.11 |
| HGX B200 8-GPU server | $59,656 | **$2.80** | $1.76 | $0.23 | $0.57 | $0.24 |
| GB200 NVL72 rack | $47,917 | **$2.35** | $1.41 | $0.22 | $0.53 | $0.19 |
| GB300 NVL72 rack | $79,861 | **$3.52** | $2.36 | $0.24 | $0.59 | $0.32 |

Capital is depreciation plus financing. Capex includes the network and everything else around
the servers.

Against public on-demand prices:

| Quote | List price | Model cost | Gross margin | Breaks even at | Payback |
|---|---:|---:|---:|---:|---:|
| Lambda, H100 | $4.59 | $1.51 | 67% | 28% utilization | 12 months |
| CoreWeave, H100 | $8.07 | $1.51 | 81% | 16% utilization | 6 months |
| Lambda, B200 | $7.69 | $2.80 | 64% | 31% utilization | 14 months |
| CoreWeave, B200 | $14.38 | $2.80 | 81% | 17% utilization | 7 months |
| CoreWeave, GB200 | $13.77 | $2.35 | 83% | 15% utilization | 6 months |

## What the numbers say

**Capital is most of the cost, and electricity barely matters.** Depreciation and financing
are 55% of an H100-hour and 67% of a GB300-hour. Power is 7 to 11%. Moving the electricity
price across the full range of the last twelve months of US industrial prices (8.29 to
9.77¢/kWh) changes a GB300-hour by 4 cents.

**Colocation costs more than the power it delivers.** Rent is charged per kW of capacity, so
a server's power rating matters more through the rent ($0.40 an H100-hour) than through the
electricity bill ($0.17).

**The two numbers that matter are not prices.** How many hours you sell and how long you
depreciate the hardware over move the answer more than anything you can look up. A GB300
sold 60% of the time costs $4.98 an hour; sold 95% of the time, $3.15. Depreciating over 4
years instead of 6 (Nebius's schedule instead of CoreWeave's) takes it from $3.52 to $4.43.
Both are assumptions, which is why the dashboard puts them first.

**On-demand list prices are 2.7 to 5.9 times the model's cost.** That doesn't mean clouds
earn 80% margins. Most capacity is sold on committed contracts at prices nobody publishes,
and on-demand capacity sits idle more often. A better way to read the table: at Lambda's
list price, an H100 covers its full cost if it is rented 28% of the time.

**The rack comes out cheaper per GPU than the 8-GPU server.** GB200 NVL72 costs $2.35 a
GPU-hour against $2.80 for HGX B200, because the rack's estimated price works out to about
$41,700 per GPU against $51,900. The two prices come from different sources, so I'd treat
the gap as a direction rather than a measurement.

**An independent estimate is lower, and I think I know why.** Data Gravity puts a GB300
NVL72 at $2.60 to $2.90 per utilized GPU-hour at 80 to 90% utilization. This model says
$3.32 to $3.74 at the same utilization, and $2.78 to $3.13 without the financing cost. Their
figure looks like straight-line depreciation over about five years with no cost of capital.
That is my reading of their numbers; the article doesn't say. The cross-check passes within
15% once financing is set aside, and it is the one check that warns instead of failing when
the two disagree, since a second opinion is a reason to look rather than proof.

## How the model works

For each system, with every input from [`inputs/`](inputs/):

```text
capex          = server price × (1 + network share + other capex share)
depreciation   = (capex − residual value) / useful life                 straight line
capital        = (capex − discounted residual) × r / (1 − (1 + r)^−n)    level annual payment
financing      = capital − depreciation
power          = rated kW × average draw × PUE × 8,760 h × $/kWh
colocation     = rated kW × $/kW/month × 12
support        = capex × annual support share

cost per sold GPU-hour = (sum of the above) / GPUs / (8,760 h × utilization)
```

`r` is the cost of capital and `n` the useful life. Capital is the payment that would repay
the hardware over its life at that rate, so financing is whatever that payment adds on top of
plain depreciation. It is computed with `log1p` and `expm1` so that a rate near zero lands
smoothly on straight-line depreciation instead of dividing by a rounding error; a property
test found that one.

Against a rental price, gross margin is `1 − cost / price`, break-even utilization is the
share of hours that has to be sold at that price to cover the full annual cost, and payback
is capex over the monthly operating profit, undiscounted.

## Inputs

Every input says how much to trust it:

- **quoted**: the number is on the cited page.
- **estimate**: derived from cited numbers, or a published estimate rather than a list price.
- **assumption**: my judgement, with the reason written next to it. The sensitivity analysis
  shows how much each one matters.

| Input | Value | Source |
|---|---|---|
| Electricity | 8.95¢/kWh | EIA, mean of 12 months of US industrial prices |
| PUE | 1.54 | Uptime Institute Global Data Center Survey 2025 |
| Colocation rent | $196.25/kW/month | CBRE North America Data Center Trends H2 2025 |
| Cost of capital | 8.53% | SOFR plus the spread on CoreWeave's May 2026 loan facility |
| Useful life | 6 years | CoreWeave's depreciation schedule (Nebius uses 4) |
| Server prices | $195k to $5.0M | American Compute (HGX H100, B200), Data Gravity (NVL72 racks) |
| Server power | 10.2 to 135 kW | NVIDIA spec sheets; GB300 via Spheron, citing Lenovo's product guide |
| Utilization, average draw, network and support shares, residual value | | Assumptions |

Values derived from other numbers keep those numbers: the electricity price is stored as the
twelve monthly figures plus "mean, then cents to dollars", and the cost of capital as SOFR
plus the spread. A check recomputes both, so the value and its working can't drift apart.
`gputco sources` lists every source with the date it was last checked.

## Checks

`gputco check` runs these on every build. A failure blocks the release; a warning blocks it
until someone writes a reason for accepting it in [`inputs/model.yaml`](inputs/model.yaml).

| Check | Catches |
|---|---|
| `input.units` | an input in a different unit from the one the model expects |
| `input.bounds` | values outside a plausible range, including per-GPU price and power, so a wrong GPU count fails even when the count itself looks fine |
| `input.ranges` | a value outside the range its own sensitivity analysis uses |
| `input.derivations` | a derived value that no longer matches its observations |
| `input.sources` | a quoted or estimated value without a linked, dated source, or an assumption without a written reason |
| `input.staleness` | sources not checked within 120 days of the release date, or dated after it |
| `rental.references`, `rental.bounds` | quotes for unknown systems, and implausible per-GPU prices (usually a per-instance price read as per-GPU) |
| `rental.spread` | two providers more than 1.5× apart for the same GPU (warning) |
| `output.sum`, `output.positive`, `output.bounds` | components that don't add up to the total, and results outside $0.25 to $25 per GPU-hour |
| `output.monotonic` | a model change that breaks the obvious directions: pricier hardware, power or rent must cost more; more utilization, a longer life or a higher resale value must cost less |
| `benchmark` | disagreement with an independent published estimate (warning) |
| `release.*` | an input changed since the last release with no reason given, an output that moved without a changed input to explain it, and a model change that would alter old releases without a methodology version bump |

This release has two warnings, both reviewed: CoreWeave lists H100 and B200 well above
Lambda. Both prices were confirmed on the providers' pages, and the dashboard shows both.

## Try it

```bash
git clone https://github.com/sahilkalgutkar/gpu-tco && cd gpu-tco
make demo
```

`make demo` runs the checks on the real inputs, then on four copies with one typical mistake
each, and fails unless each mistake is caught by the check meant for it:

```text
=== electricity typed in cents instead of dollars
fail  input.bounds.global.electricity_usd_per_kwh
      8.94833 USD/kWh is outside the plausible 0.02-0.5

=== an 8-GPU server entered as 80 GPUs
fail  input.bounds.hgx-h100.system_price_usd
      2,437.5 USD per GPU (195,000 / 80 GPUs) is outside the plausible 10,000-150,000 per GPU

=== a per-instance rental price read as per-GPU
fail  rental.bounds.CoreWeave.hgx-h100
      $64.56/GPU-hour is outside the plausible $0.10-$50.00 (quoted per gpu: check gpus_per_instance)

=== an input changed for the next release without saying why
fail  release.undocumented_change.global.pue
      global.pue changed from 1.54 to 1.45 with no entry in model.yaml `changes`

=== the same change, with a reason in model.yaml
15 passed, 2 warnings (2 acknowledged), 0 failed
```

The rest of the CLI:

```bash
gputco show                     # cost per GPU-hour for every system, and the rental table
gputco sensitivity gb300-nvl72  # which inputs move one system's cost the most
gputco sources                  # every source and when it was last checked
gputco check --strict           # every check; open warnings count as failures
gputco release                  # check, then write releases/<version>.json
```

And the dashboard, on http://localhost:3000:

```bash
make dashboard-dev
```

## Making a new release

1. Edit the inputs. Update the source's `accessed` date when you re-check a page.
2. Bump `version` in `inputs/model.yaml`, and add an entry to `changes` for every input you
   changed, saying why.
3. `gputco release` writes `releases/<version>.json` if every check passes and every warning
   has a reason. It compares against the previous release: outputs may only move because a
   documented input moved.
4. `make data` regenerates the dashboard's copy. CI fails if it is out of date.

Changing the formulas is different. Every build replays the previous release through the
current code, and if its numbers change, `methodology_version` has to be bumped and the
reason added under [Methodology changes](#methodology-changes). Old releases stay as they
were published rather than being quietly restated.

## The dashboard

The dashboard is a static site with no server. It reads the published release at build
time, and when you move an assumption it recomputes everything in the browser with a
TypeScript copy of the model. Two copies of the same arithmetic can drift apart, so
`gputco vectors` writes 304 test cases from the Python model (random scenarios across every
input's plausible range, plus the release's own systems), and the dashboard's tests require
the TypeScript model to match all of them to within 1e-9.

It labels anything that is not the published release, shows each chart as a table too, and
has a page of every check with its result.

## What this leaves out

- **Committed-contract prices.** The rental comparison uses on-demand list prices, the only
  ones published. Margins on real contracts are lower.
- **Real purchase prices.** NVIDIA publishes no list prices. Server prices are resale
  valuations and analyst estimates, and the GB300 range is wide ($5.0M to $6.5M).
- **Staff, software licences, spares and failures**, except as the support share of capex.
- **Taxes, egress and regional differences.** Electricity is a US industrial average and PUE
  a global average, which is conservative for a new liquid-cooled hall.
- **A utilization measurement.** 85% is an assumption, and it is the input that matters most.

## Methodology changes

- **v1** (release 2026.12.0): first published version.

## Layout

```text
inputs/        the model's inputs, one YAML file per system, each value with its sources
releases/      published releases, never edited after the fact
src/gputco/    model, loader, checks, release diffing, sensitivity, CLI
tests/         hand-worked examples, property tests, and a seeded mistake for every check
scripts/       the end-to-end demo
dashboard/     Next.js static site and the TypeScript model
```

## License

MIT. Built by Sahil Kalgutkar. Not affiliated with any vendor, cloud or research firm, and
the numbers are estimates, not quotes.
