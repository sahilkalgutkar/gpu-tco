// Types for data/release.json (written by `gputco build`), and helpers that turn a release
// plus a scenario into the numbers the dashboard draws.

import releaseJson from "@/data/release.json";
import {
  type AssumptionKey,
  type Assumptions,
  type Cost,
  type Hardware,
  type RentalEconomics,
  compute,
  rentalEconomics,
} from "./model";

export type Confidence = "quoted" | "estimate" | "assumption";
export type Status = "pass" | "warn" | "fail";

export interface Source {
  title: string;
  url?: string;
  accessed?: string;
  note?: string;
}

export interface InputValue {
  label: string;
  value: number;
  unit: string;
  confidence: Confidence;
  range: [number, number] | null;
  sources: Source[];
  observations?: { label: string; value: number }[];
  derive?: { op: string; scale: number };
}

export interface Swing {
  key: string;
  label: string;
  unit: string;
  base_value: number;
  low_value: number;
  high_value: number;
  base_cost: number;
  cost_at_low: number;
  cost_at_high: number;
  range_basis: string;
}

export interface SystemResult {
  id: string;
  name: string;
  gpu: string;
  cost: Cost;
  sensitivity: Swing[];
}

export interface RentalResult {
  provider: string;
  system: string;
  term: string;
  quoted_usd_per_hour: number;
  quoted_per: "gpu" | "instance";
  gpus_per_instance: number;
  source: Source;
  economics: RentalEconomics;
}

export interface BenchmarkResult {
  id: string;
  system: string;
  low_usd_per_gpu_hour: number;
  high_usd_per_gpu_hour: number;
  utilization: [number, number];
  tolerance: number;
  source: Source;
  model_low: number;
  model_high: number;
  model_ex_financing_low: number;
  model_ex_financing_high: number;
  agrees: boolean;
  agrees_ex_financing: boolean;
}

export interface CheckResult {
  id: string;
  family: string;
  status: Status;
  message: string;
  acknowledged: string | null;
}

export interface Release {
  schema_version: number;
  generated_by: string;
  model: { version: string; as_of: string; methodology_version: number };
  changes: { input: string; reason: string }[];
  inputs: {
    global: Record<AssumptionKey, InputValue>;
    systems: Record<
      string,
      {
        name: string;
        gpu: string;
        vendor: string;
        fields: Record<keyof Hardware, InputValue>;
      }
    >;
  };
  results: {
    systems: SystemResult[];
    rentals: RentalResult[];
    benchmarks: BenchmarkResult[];
  };
  previous: { version: string; as_of: string; costs: Record<string, number> } | null;
  checks: CheckResult[];
}

export const release = releaseJson as unknown as Release;

export function releaseAssumptions(r: Release): Assumptions {
  const g = r.inputs.global;
  return Object.fromEntries(
    Object.entries(g).map(([key, input]) => [key, input.value]),
  ) as unknown as Assumptions;
}

export function hardwareFor(r: Release, systemId: string): Hardware {
  const f = r.inputs.systems[systemId].fields;
  return {
    gpus_per_system: f.gpus_per_system.value,
    system_price_usd: f.system_price_usd.value,
    system_power_kw: f.system_power_kw.value,
  };
}

export function usdPerGpuHour(q: RentalResult): number {
  return q.quoted_per === "gpu" ? q.quoted_usd_per_hour : q.quoted_usd_per_hour / q.gpus_per_instance;
}

export interface ScenarioSystem {
  id: string;
  name: string;
  gpu: string;
  gpus: number;
  cost: Cost;
  releaseCost: number;
}

export interface ScenarioRental extends RentalResult {
  scenario: RentalEconomics;
}

/** Every number the dashboard draws, for one set of assumptions. */
export function runScenario(r: Release, a: Assumptions) {
  const systems: ScenarioSystem[] = r.results.systems.map((s) => ({
    id: s.id,
    name: s.name,
    gpu: s.gpu,
    gpus: hardwareFor(r, s.id).gpus_per_system,
    cost: compute(a, hardwareFor(r, s.id)),
    releaseCost: s.cost.per_gpu_hour_total,
  }));
  const byId = Object.fromEntries(systems.map((s) => [s.id, s]));
  const rentals: ScenarioRental[] = r.results.rentals.map((q) => ({
    ...q,
    scenario: rentalEconomics(a, byId[q.system].cost, usdPerGpuHour(q)),
  }));
  return { systems, rentals };
}

/** One system's sensitivity swings, recomputed around the current scenario. The low and high
 * values of each input come from the release (its sourced range, or ±20%). */
export function scenarioSensitivity(r: Release, a: Assumptions, systemId: string): Swing[] {
  const system = r.results.systems.find((s) => s.id === systemId);
  if (!system) return [];
  const h = hardwareFor(r, systemId);
  const base = compute(a, h).per_gpu_hour_total;
  const swings = system.sensitivity.map((sw) => {
    let low: number, high: number;
    if (sw.key in a) {
      const key = sw.key as AssumptionKey;
      low = compute({ ...a, [key]: sw.low_value }, h).per_gpu_hour_total;
      high = compute({ ...a, [key]: sw.high_value }, h).per_gpu_hour_total;
    } else {
      const key = sw.key as keyof Hardware;
      low = compute(a, { ...h, [key]: sw.low_value }).per_gpu_hour_total;
      high = compute(a, { ...h, [key]: sw.high_value }).per_gpu_hour_total;
    }
    return {
      ...sw,
      base_value: sw.key in a ? a[sw.key as AssumptionKey] : sw.base_value,
      base_cost: base,
      cost_at_low: low,
      cost_at_high: high,
    };
  });
  return swings.sort(
    (x, y) =>
      Math.abs(y.cost_at_high - y.cost_at_low) - Math.abs(x.cost_at_high - x.cost_at_low) ||
      (x.key < y.key ? -1 : x.key > y.key ? 1 : 0), // same tie-break as Python's sort
  );
}
