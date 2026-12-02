"use client";

import { formatInput, usd } from "@/lib/format";
import type { Swing } from "@/lib/release";
import { useWidth } from "@/lib/useWidth";
import { COMPACT_BELOW } from "./CostChart";
import { Swatch, markProps, useTooltip } from "./Tooltip";

const BAR_H = 14;
const AXIS_H = 26;
const LOW = "var(--series-1)";
const HIGH = "var(--series-2)";

/** One-at-a-time sensitivity: each input swung across its range, everything else held at the
 * scenario. Bars run from the base cost to the cost with the input at each end. */
export function Tornado({ swings, base }: { swings: Swing[]; base: number }) {
  const [ref, width] = useWidth<HTMLDivElement>();
  const tooltip = useTooltip();
  const compact = width < COMPACT_BELOW;
  // Narrow: each input's name sits above its bar, and the plot keeps a margin on both sides
  // for the figures at the ends of the top bar.
  const left = compact ? 44 : 250;
  const rowH = compact ? 42 : 30;
  const plotW = Math.max(width - left - (compact ? 44 : 56), 120);
  const values = swings.flatMap((s) => [s.cost_at_low, s.cost_at_high, base]);
  const lo = Math.min(...values);
  const hi = Math.max(...values);
  const pad = (hi - lo) * 0.06 || 0.1;
  const x0 = lo - pad;
  const x1 = hi + pad;
  const x = (v: number) => left + ((v - x0) / (x1 - x0)) * plotW;
  const height = swings.length * rowH + AXIS_H;
  const top = swings[0];
  const rowY = (i: number) => (compact ? i * rowH + 22 : i * rowH + (rowH - BAR_H) / 2);

  const bar = (s: Swing, cost: number, end: "low" | "high", y: number) => {
    if (cost === base) return null;
    const color = end === "low" ? LOW : HIGH;
    const inputValue = end === "low" ? s.low_value : s.high_value;
    const left = Math.min(x(cost), x(base));
    const w = Math.max(Math.abs(x(cost) - x(base)), 1);
    return (
      <rect
        key={end}
        x={left}
        y={y}
        width={w}
        height={BAR_H}
        rx={2}
        fill={color}
        {...markProps(
          tooltip,
          left + w / 2,
          y,
          `${s.label} at ${formatInput(inputValue, s.unit)}: ${usd(cost)} per GPU-hour`,
          <>
            <strong>{usd(cost)}</strong> per GPU-hour ({cost > base ? "+" : "−"}
            {usd(Math.abs(cost - base))})
            <br />
            <span className="key" style={{ background: color }} />
            {s.label} at {formatInput(inputValue, s.unit)}
          </>,
        )}
      />
    );
  };

  return (
    <div>
      <div className="legend" aria-label="Legend">
        <span className="legend-item">
          <Swatch color={LOW} />
          Input at the low end of its range
        </span>
        <span className="legend-item">
          <Swatch color={HIGH} />
          Input at the high end
        </span>
      </div>
      <div className="chart" ref={ref}>
        <svg width={width} height={height} role="group" aria-label="Sensitivity of cost per GPU-hour">
          {compact ? (
            // Broken into one tick per bar, so it never runs through a name.
            swings.map((s, i) => (
              <line
                key={s.key}
                x1={x(base)}
                x2={x(base)}
                y1={rowY(i) - 3}
                y2={rowY(i) + BAR_H + 3}
                stroke="var(--axis)"
              />
            ))
          ) : (
            <line x1={x(base)} x2={x(base)} y1={0} y2={height - AXIS_H} stroke="var(--axis)" />
          )}
          <text x={x(base)} y={height - 8} textAnchor="middle" className="strong num">
            {usd(base)}
          </text>
          {swings.map((s, i) => {
            const y = rowY(i);
            return (
              <g key={s.key}>
                <text x={0} y={compact ? y - 6 : y + 11}>
                  <tspan className="strong" style={{ fill: "var(--ink)" }}>
                    {s.label}
                  </tspan>
                  <tspan dx={8}>
                    {formatInput(s.low_value, s.unit)} → {formatInput(s.high_value, s.unit)}
                  </tspan>
                </text>
                {bar(s, s.cost_at_low, "low", y)}
                {bar(s, s.cost_at_high, "high", y)}
              </g>
            );
          })}
          {top && (
            <>
              <text
                x={x(Math.min(top.cost_at_low, top.cost_at_high)) - 6}
                y={rowY(0) + 11}
                textAnchor="end"
                className="num"
              >
                {usd(Math.min(top.cost_at_low, top.cost_at_high))}
              </text>
              <text
                x={x(Math.max(top.cost_at_low, top.cost_at_high)) + 6}
                y={rowY(0) + 11}
                className="num"
              >
                {usd(Math.max(top.cost_at_low, top.cost_at_high))}
              </text>
            </>
          )}
        </svg>
        {tooltip.node}
      </div>
      <details className="more">
        <summary>Show as table</summary>
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>Input</th>
                <th className="r">Low</th>
                <th className="r">High</th>
                <th className="r">Cost at low</th>
                <th className="r">Cost at high</th>
                <th>Range from</th>
              </tr>
            </thead>
            <tbody>
              {swings.map((s) => (
                <tr key={s.key}>
                  <td>{s.label}</td>
                  <td className="r num">{formatInput(s.low_value, s.unit)}</td>
                  <td className="r num">{formatInput(s.high_value, s.unit)}</td>
                  <td className="r num">{usd(s.cost_at_low, 3)}</td>
                  <td className="r num">{usd(s.cost_at_high, 3)}</td>
                  <td>{s.range_basis === "range" ? "input file" : "±20%"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </details>
    </div>
  );
}
