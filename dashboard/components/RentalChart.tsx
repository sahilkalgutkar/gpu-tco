"use client";

import { niceTicks, pct, usd } from "@/lib/format";
import type { ScenarioRental, ScenarioSystem } from "@/lib/release";
import { useWidth } from "@/lib/useWidth";
import { COMPACT_BELOW } from "./CostChart";
import { Swatch, markProps, useTooltip } from "./Tooltip";

const AXIS_H = 26;
/** Rough width of a 12px label, enough to keep two labels from landing on each other. */
const textWidth = (s: string) => s.length * 6.8;
const COST = "var(--series-1)";
const QUOTE = "var(--series-2)";

/** Dumbbell: the model's cost per sold GPU-hour against each provider's on-demand list price.
 * The hairline between them is the gross margin a seller would make at that price. */
export function RentalChart({
  systems,
  rentals,
}: {
  systems: ScenarioSystem[];
  rentals: ScenarioRental[];
}) {
  const [ref, width] = useWidth<HTMLDivElement>();
  const tooltip = useTooltip();
  const compact = width < COMPACT_BELOW;
  const labelW = compact ? 0 : 176;
  const rowH = compact ? 84 : 64;
  const plotW = Math.max(width - labelW - 24, 120);
  const max = Math.max(
    ...systems.map((s) => s.cost.per_gpu_hour_total),
    ...rentals.map((r) => r.scenario.usd_per_gpu_hour),
  );
  const ticks = niceTicks(max, 6);
  const xMax = ticks[ticks.length - 1];
  const x = (v: number) => labelW + (v / xMax) * plotW;
  const height = systems.length * rowH + AXIS_H;

  return (
    <div>
      <div className="legend" aria-label="Legend">
        <span className="legend-item">
          <Swatch color={COST} shape="dot" />
          Model cost per sold GPU-hour
        </span>
        <span className="legend-item">
          <Swatch color={QUOTE} shape="dot" />
          On-demand list price, labelled by provider
        </span>
      </div>
      <div className="chart" ref={ref}>
        <svg width={width} height={height} role="group" aria-label="Model cost against rental prices">
          {ticks.map((t) => (
            <g key={t}>
              <line x1={x(t)} x2={x(t)} y1={0} y2={height - AXIS_H} stroke="var(--grid)" />
              <text x={x(t)} y={height - 8} textAnchor="middle" className="num">
                {usd(t, 0)}
              </text>
            </g>
          ))}
          {systems.map((s, row) => {
            const cy = compact ? row * rowH + 48 : row * rowH + 30;
            const quotes = rentals
              .filter((r) => r.system === s.id)
              .sort((a, b) => a.scenario.usd_per_gpu_hour - b.scenario.usd_per_gpu_hour);
            const cost = s.cost.per_gpu_hour_total;
            const far = Math.max(cost, ...quotes.map((q) => q.scenario.usd_per_gpu_hour));
            // Labels go above the line, left to right; one that would run into the label
            // before it drops below instead, where the cost label is the only other text.
            const costLabel = usd(cost);
            let aboveEnd = -Infinity;
            let belowEnd = x(cost) + textWidth(costLabel) / 2;
            const placed = quotes.map((q) => {
              const qx = x(q.scenario.usd_per_gpu_hour);
              const text = `${q.provider} ${usd(q.scenario.usd_per_gpu_hour)}`;
              const w = textWidth(text);
              // Near the right edge, end the label at the dot instead of centring it.
              const anchor: "end" | "middle" = qx + w / 2 > width ? "end" : "middle";
              const start = anchor === "end" ? qx + 6 - w : qx - w / 2;
              const end = anchor === "end" ? qx + 6 : qx + w / 2;
              let side: "above" | "below" = "above";
              if (start < aboveEnd + 6 && start >= belowEnd + 6) side = "below";
              if (side === "above") aboveEnd = end;
              else belowEnd = end;
              return { q, qx, text, anchor, side };
            });
            return (
              <g key={s.id}>
                {compact ? (
                  <text x={0} y={cy - 30}>
                    <tspan className="strong" style={{ fill: "var(--ink)" }}>
                      {s.name}
                    </tspan>
                    {quotes.length === 0 && " · no public on-demand price"}
                  </text>
                ) : (
                  <>
                    <text x={0} y={cy + 4} className="strong">
                      {s.name}
                    </text>
                    {quotes.length === 0 && (
                      <text x={0} y={cy + 20}>
                        no public on-demand price
                      </text>
                    )}
                  </>
                )}
                <line x1={x(cost)} x2={x(far)} y1={cy} y2={cy} stroke="var(--axis)" strokeWidth={2} />
                {placed.map(({ q, qx, text, anchor, side }) => {
                  const e = q.scenario;
                  return (
                    <g key={q.provider}>
                      <text
                        x={anchor === "end" ? qx + 6 : qx}
                        y={side === "above" ? cy - 12 : cy + 20}
                        textAnchor={anchor}
                        className="num"
                      >
                        {text}
                      </text>
                      <circle cx={qx} cy={cy} r={6} fill={QUOTE} stroke="var(--surface)" strokeWidth={2} />
                      {/* The hit target is bigger than the dot. */}
                      <circle
                        cx={qx}
                        cy={cy}
                        r={13}
                        fill="transparent"
                        {...markProps(
                          tooltip,
                          qx,
                          cy - 8,
                          `${q.provider} ${s.name}: ${usd(e.usd_per_gpu_hour)} per GPU-hour, ${pct(e.gross_margin)} margin`,
                          <>
                            <strong>{usd(e.usd_per_gpu_hour)}</strong> per GPU-hour, {q.term}
                            <br />
                            <span className="key" style={{ background: QUOTE }} />
                            {q.provider} · {pct(e.gross_margin)} gross margin
                            <br />
                            breaks even at {pct(e.breakeven_utilization)} utilization
                          </>,
                        )}
                      />
                    </g>
                  );
                })}
                <circle cx={x(cost)} cy={cy} r={6} fill={COST} stroke="var(--surface)" strokeWidth={2} />
                <circle
                  cx={x(cost)}
                  cy={cy}
                  r={13}
                  fill="transparent"
                  {...markProps(
                    tooltip,
                    x(cost),
                    cy - 8,
                    `${s.name}: model cost ${usd(cost)} per GPU-hour`,
                    <>
                      <strong>{usd(cost)}</strong> per sold GPU-hour
                      <br />
                      <span className="key" style={{ background: COST }} />
                      Model cost · {s.name}
                    </>,
                  )}
                />
                <text x={x(cost)} y={cy + 20} textAnchor="middle" className="strong num">
                  {costLabel}
                </text>
              </g>
            );
          })}
        </svg>
        {tooltip.node}
      </div>
      <div className="table-wrap" style={{ marginTop: 12 }}>
        <table>
          <thead>
            <tr>
              <th>Quote</th>
              <th className="r">List price</th>
              <th className="r">Model cost</th>
              <th className="r">Gross margin</th>
              <th className="r">Break-even utilization</th>
              <th className="r">Payback</th>
              <th>Source</th>
            </tr>
          </thead>
          <tbody>
            {rentals.map((q) => {
              const e = q.scenario;
              const name = systems.find((s) => s.id === q.system)?.name ?? q.system;
              return (
                <tr key={`${q.provider}-${q.system}`}>
                  <td>
                    {q.provider} · {name}
                  </td>
                  <td className="r num">{usd(e.usd_per_gpu_hour)}</td>
                  <td className="r num">{usd(e.cost_per_gpu_hour)}</td>
                  <td className="r num">{pct(e.gross_margin)}</td>
                  <td className="r num">{pct(e.breakeven_utilization)}</td>
                  <td className="r num">
                    {e.payback_months === null ? "never" : `${e.payback_months.toFixed(0)} months`}
                  </td>
                  <td>
                    {q.source.url ? (
                      <a href={q.source.url} target="_blank" rel="noreferrer">
                        pricing page
                      </a>
                    ) : null}{" "}
                    <span className="source-note">
                      {q.quoted_per === "instance"
                        ? `${usd(q.quoted_usd_per_hour)}/hr for ${q.gpus_per_instance} GPUs`
                        : "quoted per GPU"}
                      , {q.source.accessed}
                    </span>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </div>
  );
}
