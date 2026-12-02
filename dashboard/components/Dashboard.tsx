"use client";

import { useMemo, useState } from "react";
import { formatDate, pct, signedPct, usd } from "@/lib/format";
import { type Assumptions, compute } from "@/lib/model";
import {
  type Release,
  hardwareFor,
  releaseAssumptions,
  runScenario,
  scenarioSensitivity,
} from "@/lib/release";
import { ChecksPanel, checkCounts } from "./ChecksPanel";
import { CostChart } from "./CostChart";
import { InputsTable } from "./InputsTable";
import { RentalChart } from "./RentalChart";
import { ScenarioPanel, changedKeys } from "./ScenarioPanel";
import { StatusIcon } from "./StatusIcon";
import { Tornado } from "./Tornado";

const REPO = "https://github.com/sahilkalgutkar/gpu-tco";

export function Dashboard({ release }: { release: Release }) {
  const base = useMemo(() => releaseAssumptions(release), [release]);
  const [a, setA] = useState<Assumptions>(base);
  const [selected, setSelected] = useState(release.results.systems.at(-1)?.id ?? "");
  const { systems, rentals } = useMemo(() => runScenario(release, a), [release, a]);
  const swings = useMemo(() => scenarioSensitivity(release, a, selected), [release, a, selected]);
  const isScenario = changedKeys(a, base).length > 0;
  const counts = checkCounts(release.checks);
  const selectedSystem = systems.find((s) => s.id === selected);
  const m = release.model;

  return (
    <main>
      <header>
        <div className="eyebrow">
          Release {m.version} · data as of {formatDate(m.as_of)} · methodology v{m.methodology_version}
        </div>
        <h1>What a GPU-hour costs</h1>
        <p className="lede">
          The cost of owning and running one data-center GPU for an hour someone pays for:
          buying the servers and network, financing them, powering and housing them, and
          keeping them running. Every input below links to where it came from, and a release is
          only published here after it passes {counts.pass + counts.warn + counts.fail} checks.
        </p>
        <div className="status-strip" aria-label="Release checks">
          <span className="status-item">
            <StatusIcon status="pass" /> {counts.pass} checks passed
          </span>
          {counts.warn > 0 && (
            <span className="status-item">
              <StatusIcon status="warn" acknowledged />
              {counts.warn} warning{counts.warn > 1 ? "s" : ""}, {counts.reviewed} reviewed
            </span>
          )}
          <span className="status-item">
            <StatusIcon status={counts.fail ? "fail" : "pass"} /> {counts.fail} failed
          </span>
          <a href="#checks">see all checks</a>
        </div>
      </header>

      <ScenarioPanel
        inputs={release.inputs.global}
        base={base}
        value={a}
        onChange={setA}
        version={m.version}
      />

      <section className="tiles" aria-label="Cost per sold GPU-hour by system">
        {systems.map((s) => {
          const delta = s.cost.per_gpu_hour_total / s.releaseCost - 1;
          return (
            <div className="tile" key={s.id}>
              <div className="label">{s.name}</div>
              <div className="value">
                {usd(s.cost.per_gpu_hour_total)} <small>/ GPU-hour</small>
              </div>
              <div className="meta">
                {usd(s.cost.capex_per_gpu, 0)} capex per GPU
                {isScenario && Math.abs(delta) > 1e-12 && (
                  <>
                    {" · "}
                    <span className={delta > 0 ? "delta-up" : "delta-down"}>
                      {signedPct(delta)} vs release
                    </span>
                  </>
                )}
              </div>
            </div>
          );
        })}
      </section>

      <section className="card" aria-labelledby="breakdown-title">
        <div className="card-head">
          <div>
            <h2 id="breakdown-title">Where the cost goes</h2>
            <p className="sub">
              Per sold GPU-hour at {pct(a.utilization)} utilization. Depreciation and financing
              together are the level payment that repays the hardware over{" "}
              {a.useful_life_years} years at {pct(a.cost_of_capital, 2)}.
            </p>
          </div>
        </div>
        <CostChart systems={systems} showRelease={isScenario} />
      </section>

      <section className="card" aria-labelledby="rental-title">
        <div className="card-head">
          <div>
            <h2 id="rental-title">Against what clouds charge</h2>
            <p className="sub">
              On-demand list prices, copied from each provider&apos;s pricing page. Committed
              contracts are cheaper and not public, so read these margins as a ceiling.
            </p>
          </div>
        </div>
        <RentalChart systems={systems} rentals={rentals} />
      </section>

      <section className="card" aria-labelledby="sensitivity-title">
        <div className="card-head">
          <div>
            <h2 id="sensitivity-title">What moves the number</h2>
            <p className="sub">
              Each input swung across its range with everything else held where the scenario
              puts it. Sourced ranges come from the input files; the rest swing ±20%.
            </p>
          </div>
          <div className="segmented" role="group" aria-label="System">
            {release.results.systems.map((s) => (
              <button
                key={s.id}
                type="button"
                aria-pressed={s.id === selected}
                onClick={() => setSelected(s.id)}
              >
                {s.gpu.replace("NVIDIA ", "").replace(/\s*\(.*\)/, "")}
              </button>
            ))}
          </div>
        </div>
        {selectedSystem && (
          <Tornado swings={swings} base={selectedSystem.cost.per_gpu_hour_total} />
        )}
      </section>

      <Benchmarks release={release} a={a} />

      <section className="card" aria-labelledby="inputs-title">
        <div className="card-head">
          <div>
            <h2 id="inputs-title">Inputs and sources</h2>
            <p className="sub">
              <b>Quoted</b>: the number is on the cited page. <b>Estimate</b>: derived from cited
              numbers, or a published estimate rather than a list price. <b>Assumption</b>: my
              judgement, with the reason given; the sensitivity chart shows how much each one
              matters.
            </p>
          </div>
        </div>
        <InputsTable release={release} />
      </section>

      <section className="card" id="checks" aria-labelledby="checks-title">
        <div className="card-head">
          <div>
            <h2 id="checks-title">Checks on this release</h2>
            <p className="sub">
              Units, plausible bounds, source dates, derived values, rental price conversions,
              output invariants and a cross-check against an independent estimate. A failure
              blocks the release; a warning needs a written reason before it ships.
            </p>
          </div>
        </div>
        <ChecksPanel checks={release.checks} />
      </section>

      <footer className="footer">
        <p>
          An independent model built from public sources by Sahil Kalgutkar. It is not affiliated
          with any vendor, cloud or research firm, and the numbers are estimates, not quotes.{" "}
          <a href={REPO}>Code, inputs and methodology on GitHub</a>.
        </p>
      </footer>
    </main>
  );
}

function Benchmarks({ release, a }: { release: Release; a: Assumptions }) {
  if (release.results.benchmarks.length === 0) return null;
  return (
    <section className="card" aria-labelledby="crosscheck-title">
      <div className="card-head">
        <div>
          <h2 id="crosscheck-title">Cross-check</h2>
          <p className="sub">
            The model against an independent published estimate, run at the utilization the
            estimate states.
          </p>
        </div>
      </div>
      {release.results.benchmarks.map((b) => {
        const h = hardwareFor(release, b.system);
        const at = (u: number, r: number) =>
          compute({ ...a, utilization: u, cost_of_capital: r }, h).per_gpu_hour_total;
        const [uLow, uHigh] = b.utilization;
        const model = [at(uHigh, a.cost_of_capital), at(uLow, a.cost_of_capital)];
        const exFin = [at(uHigh, 0), at(uLow, 0)];
        const name = release.inputs.systems[b.system]?.name ?? b.system;
        return (
          <div key={b.id} className="two-col">
            <div>
              <h3>{name}</h3>
              <table>
                <tbody>
                  <tr>
                    <td>Published estimate</td>
                    <td className="r num">
                      {usd(b.low_usd_per_gpu_hour)}–{usd(b.high_usd_per_gpu_hour)}
                    </td>
                  </tr>
                  <tr>
                    <td>This model</td>
                    <td className="r num">
                      {usd(model[0])}–{usd(model[1])}
                    </td>
                  </tr>
                  <tr>
                    <td>This model without financing cost</td>
                    <td className="r num">
                      {usd(exFin[0])}–{usd(exFin[1])}
                    </td>
                  </tr>
                </tbody>
              </table>
              <p className="source-note">
                At {pct(uLow)}–{pct(uHigh)} utilization. Source:{" "}
                <a href={b.source.url} target="_blank" rel="noreferrer">
                  {b.source.title}
                </a>
              </p>
            </div>
            <div className="sub">
              <p style={{ marginTop: 0 }}>
                {a.cost_of_capital > 0 ? (
                  <>
                    At a {pct(a.cost_of_capital, 2)} cost of capital, financing adds{" "}
                    {usd(model[0] - exFin[0])}–{usd(model[1] - exFin[1])} per GPU-hour, which is
                    most of the gap.
                  </>
                ) : (
                  <>With the cost of capital at zero, the model carries no financing cost.</>
                )}{" "}
                The published figure is consistent with straight-line depreciation over about
                five years and no financing cost. That is my reading of its numbers; the article
                does not say so.
              </p>
              <p>
                The check passes when the model is within ±{pct(b.tolerance)} of the published
                range. It warns, rather than fails, when they disagree: a second opinion is a
                reason to look, not proof either side is wrong.
              </p>
            </div>
          </div>
        );
      })}
    </section>
  );
}
