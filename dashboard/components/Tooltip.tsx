"use client";

import { type ReactNode, useState } from "react";

export interface TipState {
  x: number;
  y: number;
  content: ReactNode;
}

/** One tooltip per chart. Marks call show() on hover and focus, hide() on leave and blur.
 * Every value a tooltip shows is also in the chart's table, so it never gates a number. */
export function useTooltip() {
  const [tip, setTip] = useState<TipState | null>(null);
  const show = (x: number, y: number, content: ReactNode) => setTip({ x, y, content });
  const hide = () => setTip(null);
  const node = tip ? (
    <div className="tooltip" role="status" style={{ left: tip.x, top: tip.y }}>
      {tip.content}
    </div>
  ) : null;
  return { show, hide, node };
}

/** Props that make an SVG mark hoverable and keyboard-focusable. */
export function markProps(
  tooltip: ReturnType<typeof useTooltip>,
  x: number,
  y: number,
  label: string,
  content: ReactNode,
) {
  return {
    className: "mark",
    tabIndex: 0,
    role: "img",
    "aria-label": label,
    onPointerEnter: () => tooltip.show(x, y, content),
    onPointerLeave: tooltip.hide,
    onFocus: () => tooltip.show(x, y, content),
    onBlur: tooltip.hide,
  };
}

export function Swatch({ color, shape = "rect" }: { color: string; shape?: "rect" | "dot" | "line" }) {
  if (shape === "dot") {
    return (
      <svg width="10" height="10" aria-hidden="true">
        <circle cx="5" cy="5" r="4.5" fill={color} />
      </svg>
    );
  }
  if (shape === "line") {
    return (
      <svg width="14" height="10" aria-hidden="true">
        <line x1="1" x2="13" y1="5" y2="5" stroke={color} strokeWidth="2" strokeLinecap="round" />
      </svg>
    );
  }
  return (
    <svg width="12" height="12" aria-hidden="true">
      <rect width="12" height="12" rx="3" fill={color} />
    </svg>
  );
}
