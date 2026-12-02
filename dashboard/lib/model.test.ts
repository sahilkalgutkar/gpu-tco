import { describe, expect, it } from "vitest";
import vectors from "@/data/parity-vectors.json";
import { COMPONENTS, type Assumptions, type Hardware, compute, rentalEconomics } from "./model";
import {
  hardwareFor,
  release,
  releaseAssumptions,
  runScenario,
  scenarioSensitivity,
} from "./release";

const REL = 1e-9;

function close(actual: number, expected: number, where: string) {
  const scale = Math.max(Math.abs(expected), 1e-12);
  if (Math.abs(actual - expected) / scale > REL) {
    throw new Error(`${where}: TypeScript ${actual} vs Python ${expected}`);
  }
}

interface Case {
  assumptions: Assumptions;
  hardware: Hardware;
  rental_usd_per_gpu_hour: number;
  cost: ReturnType<typeof compute>;
  rental: ReturnType<typeof rentalEconomics>;
}

describe("TypeScript model matches the Python model", () => {
  const cases = (vectors as { cases: Case[] }).cases;

  it(`agrees on all ${cases.length} vectors to ${REL} relative`, () => {
    expect(cases.length).toBeGreaterThan(100);
    cases.forEach((c, i) => {
      const cost = compute(c.assumptions, c.hardware);
      close(cost.per_gpu_hour_total, c.cost.per_gpu_hour_total, `case ${i} total`);
      close(cost.capex_per_gpu, c.cost.capex_per_gpu, `case ${i} capex`);
      close(cost.opex_annual_per_gpu, c.cost.opex_annual_per_gpu, `case ${i} opex`);
      for (const k of COMPONENTS) {
        close(cost.per_gpu_hour[k], c.cost.per_gpu_hour[k], `case ${i} ${k}`);
      }
      const e = rentalEconomics(c.assumptions, cost, c.rental_usd_per_gpu_hour);
      close(e.gross_margin, c.rental.gross_margin, `case ${i} margin`);
      close(e.breakeven_utilization, c.rental.breakeven_utilization, `case ${i} break-even`);
      if (c.rental.payback_months === null) {
        expect(e.payback_months, `case ${i} payback`).toBeNull();
      } else {
        close(e.payback_months!, c.rental.payback_months, `case ${i} payback`);
      }
    });
  });

  it("covers the branches the formulas take", () => {
    expect(cases.some((c) => c.assumptions.cost_of_capital === 0)).toBe(true);
    expect(cases.some((c) => c.assumptions.residual_value_fraction > 0)).toBe(true);
    expect(cases.some((c) => c.rental.payback_months === null)).toBe(true);
  });
});

describe("the release as the dashboard first draws it", () => {
  const a = releaseAssumptions(release);

  it("reproduces every published cost", () => {
    const { systems, rentals } = runScenario(release, a);
    release.results.systems.forEach((published, i) => {
      close(systems[i].cost.per_gpu_hour_total, published.cost.per_gpu_hour_total, published.id);
    });
    release.results.rentals.forEach((published, i) => {
      close(rentals[i].scenario.gross_margin, published.economics.gross_margin, published.provider);
    });
  });

  it("reproduces every published sensitivity swing", () => {
    for (const s of release.results.systems) {
      const swings = scenarioSensitivity(release, a, s.id);
      expect(swings.map((w) => w.key)).toEqual(s.sensitivity.map((w) => w.key));
      swings.forEach((w, i) => {
        close(w.cost_at_low, s.sensitivity[i].cost_at_low, `${s.id} ${w.key} low`);
        close(w.cost_at_high, s.sensitivity[i].cost_at_high, `${s.id} ${w.key} high`);
      });
    }
  });

  it("finds every system's hardware", () => {
    for (const s of release.results.systems) {
      expect(hardwareFor(release, s.id).gpus_per_system).toBeGreaterThan(0);
    }
  });
});
