"use client";

import { formatInput } from "@/lib/format";
import type { AssumptionKey, Assumptions } from "@/lib/model";
import type { InputValue } from "@/lib/release";

interface SliderSpec {
  key: AssumptionKey;
  min: number;
  max: number;
  step: number;
}

const PRIMARY: SliderSpec[] = [
  { key: "utilization", min: 0.3, max: 1, step: 0.01 },
  { key: "useful_life_years", min: 3, max: 8, step: 0.5 },
  { key: "cost_of_capital", min: 0, max: 0.2, step: 0.0025 },
  { key: "electricity_usd_per_kwh", min: 0.03, max: 0.25, step: 0.0025 },
  { key: "colo_usd_per_kw_month", min: 80, max: 400, step: 5 },
];

const SECONDARY: SliderSpec[] = [
  { key: "pue", min: 1.05, max: 2, step: 0.01 },
  { key: "power_load_factor", min: 0.4, max: 1, step: 0.01 },
  { key: "network_capex_fraction", min: 0, max: 0.3, step: 0.01 },
  { key: "other_capex_fraction", min: 0, max: 0.2, step: 0.01 },
  { key: "annual_support_fraction", min: 0, max: 0.1, step: 0.005 },
  { key: "residual_value_fraction", min: 0, max: 0.4, step: 0.01 },
];

export function changedKeys(a: Assumptions, base: Assumptions): AssumptionKey[] {
  return (Object.keys(base) as AssumptionKey[]).filter((k) => a[k] !== base[k]);
}

function Slider({
  spec,
  input,
  value,
  onChange,
}: {
  spec: SliderSpec;
  input: InputValue;
  value: number;
  onChange: (v: number) => void;
}) {
  const id = `slider-${spec.key}`;
  const changed = value !== input.value;
  return (
    <div className="slider">
      <label htmlFor={id}>
        <span>{input.label}</span>
        <output htmlFor={id} className="num">
          {formatInput(value, input.unit)}
        </output>
      </label>
      <input
        id={id}
        type="range"
        min={spec.min}
        max={spec.max}
        step={spec.step}
        value={value}
        aria-valuetext={formatInput(value, input.unit)}
        onChange={(e) => onChange(Number(e.target.value))}
      />
      <div className="was">
        {changed ? `release: ${formatInput(input.value, input.unit)}` : input.confidence}
      </div>
    </div>
  );
}

export function ScenarioPanel({
  inputs,
  base,
  value,
  onChange,
  version,
}: {
  inputs: Record<AssumptionKey, InputValue>;
  base: Assumptions;
  value: Assumptions;
  onChange: (a: Assumptions) => void;
  version: string;
}) {
  const changed = changedKeys(value, base);
  const slider = (spec: SliderSpec) => (
    <Slider
      key={spec.key}
      spec={spec}
      input={inputs[spec.key]}
      value={value[spec.key]}
      onChange={(v) => onChange({ ...value, [spec.key]: v })}
    />
  );
  const secondaryChanged = SECONDARY.some((s) => changed.includes(s.key));
  return (
    <section className="card scenario" aria-labelledby="scenario-title">
      <div className="card-head scenario-bar">
        <div>
          <h2 id="scenario-title">Scenario</h2>
          <p className="sub">
            Move any assumption and every number below recomputes in your browser. The published
            release stays as it is.
          </p>
        </div>
        <div style={{ display: "flex", gap: 10, alignItems: "center" }}>
          <span className="scenario-flag" data-active={changed.length > 0} aria-live="polite">
            {changed.length === 0
              ? `Showing release ${version}`
              : `${changed.length} assumption${changed.length > 1 ? "s" : ""} changed: not the published numbers`}
          </span>
          <button type="button" onClick={() => onChange(base)} disabled={changed.length === 0}>
            Reset
          </button>
        </div>
      </div>
      <div className="sliders">{PRIMARY.map(slider)}</div>
      <details className="more" open={secondaryChanged || undefined}>
        <summary>More assumptions</summary>
        <div className="sliders" style={{ marginTop: 12 }}>
          {SECONDARY.map(slider)}
        </div>
      </details>
    </section>
  );
}
