"use client";

import { COMPONENTS, type Component } from "@/lib/model";
import { niceTicks, pct, usd } from "@/lib/format";
import type { ScenarioSystem } from "@/lib/release";
import { useWidth } from "@/lib/useWidth";
import { Swatch, markProps, useTooltip } from "./Tooltip";

export const COMPONENT_COLORS: Record<Component, string> = {
  depreciation: "var(--series-1)",
  financing: "var(--series-2)",
  power: "var(--series-3)",
  colocation: "var(--series-4)",
  support: "var(--series-5)",
};

export const COMPONENT_LABELS: Record<Component, string> = {
  depreciation: "Depreciation",
  financing: "Financing",
  power: "Power",
  colocation: "Colocation",
  support: "Support & ops",
};

const BAR_H = 20;
const GAP = 2;
const AXIS_H = 26;
/** Below this width the system names go above the bars instead of beside them. */
export const COMPACT_BELOW = 600;

/** Right-rounded bar end, square at the baseline. */
function roundedEnd(x: number, y: number, w: number, h: number, r = 4) {
  const rr = Math.min(r, w / 2, h / 2);
  return `M${x},${y} h${w - rr} a${rr},${rr} 0 0 1 ${rr},${rr} v${h - 2 * rr} a${rr},${rr} 0 0 1 -${rr},${rr} h-${w - rr} z`;
}

export function CostChart({
  systems,
  showRelease,
}: {
  systems: ScenarioSystem[];
  showRelease: boolean;
}) {
  const [ref, width] = useWidth<HTMLDivElement>();
  const tooltip = useTooltip();
  const compact = width < COMPACT_BELOW;
  const labelW = compact ? 0 : 176;
  // On a wide chart the release figure sits after the value; on a narrow one it moves up
  // beside the name, so the value only needs room for itself.
  const valueW = compact ? 56 : showRelease ? 140 : 64;
  const rowH = compact ? 58 : 46;
  const plotW = Math.max(width - labelW - valueW, 120);
  const max = Math.max(...systems.map((s) => Math.max(s.cost.per_gpu_hour_total, s.releaseCost)));
  const ticks = niceTicks(max, 5);
  const xMax = ticks[ticks.length - 1];
  const x = (v: number) => labelW + (v / xMax) * plotW;
  const height = systems.length * rowH + AXIS_H;

  return (
    <div>
      <div className="legend" aria-label="Legend">
        {COMPONENTS.map((c) => (
          <span key={c} className="legend-item">
            <Swatch color={COMPONENT_COLORS[c]} />
            {COMPONENT_LABELS[c]}
          </span>
        ))}
        {showRelease && (
          <span className="legend-item">
            <Swatch color="var(--ink)" shape="line" />
            Published release
          </span>
        )}
      </div>
      <div className="chart" ref={ref}>
        <svg width={width} height={height} role="group" aria-label="Cost per sold GPU-hour by component">
          {ticks.map((t) => (
            <g key={t}>
              <line x1={x(t)} x2={x(t)} y1={0} y2={height - AXIS_H} stroke="var(--grid)" />
              <text x={x(t)} y={height - 8} textAnchor="middle" className="num">
                {usd(t, t % 1 === 0 ? 0 : 2)}
              </text>
            </g>
          ))}
          <line x1={labelW} x2={labelW} y1={0} y2={height - AXIS_H} stroke="var(--axis)" />
          {systems.map((s, row) => {
            const y = compact ? row * rowH + 24 : row * rowH + (rowH - BAR_H) / 2;
            const total = s.cost.per_gpu_hour_total;
            const moved = showRelease && Math.abs(total - s.releaseCost) > 0.005;
            let acc = 0;
            const parts = COMPONENTS.filter((c) => s.cost.per_gpu_hour[c] > 0);
            return (
              <g key={s.id}>
                {compact ? (
                  <text x={0} y={y - 8}>
                    <tspan className="strong" style={{ fill: "var(--ink)" }}>
                      {s.name}
                    </tspan>
                    {moved && ` · release ${usd(s.releaseCost)}`}
                  </text>
                ) : (
                  <>
                    <text x={0} y={y + 8} className="strong">
                      {s.name}
                    </text>
                    <text x={0} y={y + 24}>
                      {s.gpus} GPUs · {usd(s.cost.capex_per_gpu, 0)} each
                    </text>
                  </>
                )}
                {parts.map((c, i) => {
                  const v = s.cost.per_gpu_hour[c];
                  const x0 = x(acc);
                  acc += v;
                  const last = i === parts.length - 1;
                  const w = Math.max(x(acc) - x0 - (last ? 0 : GAP), 0.5);
                  const tip = (
                    <>
                      <strong>{usd(v)}</strong> per GPU-hour
                      <br />
                      <span className="key" style={{ background: COMPONENT_COLORS[c] }} />
                      {COMPONENT_LABELS[c]} · {pct(v / total)} of {s.name}
                    </>
                  );
                  const props = markProps(
                    tooltip,
                    x0 + w / 2,
                    y,
                    `${s.name}, ${COMPONENT_LABELS[c]}: ${usd(v)} per GPU-hour`,
                    tip,
                  );
                  return last ? (
                    <path key={c} d={roundedEnd(x0, y, w, BAR_H)} fill={COMPONENT_COLORS[c]} {...props} />
                  ) : (
                    <rect key={c} x={x0} y={y} width={w} height={BAR_H} fill={COMPONENT_COLORS[c]} {...props} />
                  );
                })}
                {/* Past the release marker too, so the two never overlap. */}
                <text
                  x={x(showRelease ? Math.max(total, s.releaseCost) : total) + 8}
                  y={y + 15}
                  className="strong num"
                >
                  {usd(total)}
                  {moved && !compact && (
                    <tspan fill="var(--ink-2)" fontWeight={400}>
                      {" "}
                      (release {usd(s.releaseCost)})
                    </tspan>
                  )}
                </text>
                {showRelease && (
                  <line
                    x1={x(s.releaseCost)}
                    x2={x(s.releaseCost)}
                    y1={y - 5}
                    y2={y + BAR_H + 5}
                    stroke="var(--ink)"
                    strokeWidth={2}
                    strokeLinecap="round"
                  >
                    <title>{`Published release: ${usd(s.releaseCost)}`}</title>
                  </line>
                )}
              </g>
            );
          })}
        </svg>
        {tooltip.node}
      </div>
      <details className="more">
        <summary>Show as table</summary>
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>System</th>
                {COMPONENTS.map((c) => (
                  <th key={c} className="r">
                    {COMPONENT_LABELS[c]}
                  </th>
                ))}
                <th className="r">Total / GPU-hour</th>
                <th className="r">Capex / GPU</th>
              </tr>
            </thead>
            <tbody>
              {systems.map((s) => (
                <tr key={s.id}>
                  <td>{s.name}</td>
                  {COMPONENTS.map((c) => (
                    <td key={c} className="r num">
                      {usd(s.cost.per_gpu_hour[c], 3)}
                    </td>
                  ))}
                  <td className="r num">
                    <strong>{usd(s.cost.per_gpu_hour_total, 3)}</strong>
                  </td>
                  <td className="r num">{usd(s.cost.capex_per_gpu, 0)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </details>
    </div>
  );
}
