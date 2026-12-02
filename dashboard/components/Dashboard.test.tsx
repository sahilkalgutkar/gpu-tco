import { fireEvent, render, screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { release } from "@/lib/release";
import { Dashboard } from "./Dashboard";

function tiles() {
  return within(screen.getByRole("region", { name: "Cost per sold GPU-hour by system" }));
}

describe("Dashboard", () => {
  it("first shows the published release, to the cent", () => {
    render(<Dashboard release={release} />);
    for (const s of release.results.systems) {
      const total = s.cost.per_gpu_hour_total.toFixed(2);
      expect(tiles().getByText(`$${total}`)).toBeInTheDocument();
    }
    expect(screen.getByText(`Showing release ${release.model.version}`)).toBeInTheDocument();
  });

  it("recomputes when a slider moves, and says the numbers are not the release", () => {
    render(<Dashboard release={release} />);
    const h100 = release.results.systems.find((s) => s.id === "hgx-h100")!;
    // Selling 100% of hours instead of 85% cuts the cost per sold hour to 85% of the release.
    fireEvent.change(screen.getByRole("slider", { name: /Utilization/ }), { target: { value: "1" } });
    const expected = (h100.cost.per_gpu_hour_total * 0.85).toFixed(2);
    expect(tiles().getByText(`$${expected}`)).toBeInTheDocument();
    expect(screen.getByText(/1 assumption changed/)).toBeInTheDocument();
    expect(screen.getAllByText(/−15\.0% vs release/).length).toBe(release.results.systems.length);

    fireEvent.click(screen.getByRole("button", { name: "Reset" }));
    expect(tiles().getByText(`$${h100.cost.per_gpu_hour_total.toFixed(2)}`)).toBeInTheDocument();
    expect(screen.getByText(`Showing release ${release.model.version}`)).toBeInTheDocument();
  });

  it("labels each cost bar with the release figure once the scenario moves it", () => {
    render(<Dashboard release={release} />);
    const chart = within(screen.getByRole("group", { name: "Cost per sold GPU-hour by component" }));
    const h100 = release.results.systems.find((s) => s.id === "hgx-h100")!;
    const published = `release $${h100.cost.per_gpu_hour_total.toFixed(2)}`;
    expect(chart.queryByText(new RegExp(published.replace("$", "\\$")))).toBeNull();

    fireEvent.change(screen.getByRole("slider", { name: /Utilization/ }), { target: { value: "1" } });
    expect(chart.getByText(new RegExp(published.replace("$", "\\$")))).toBeInTheDocument();
  });

  it("shows every source link and every check", () => {
    render(<Dashboard release={release} />);
    expect(screen.getAllByRole("link", { name: /EIA Electric Power Monthly/ }).length).toBe(1);
    for (const c of release.checks) {
      expect(screen.getByText(c.id)).toBeInTheDocument();
    }
  });

  it("switches the sensitivity chart between systems", () => {
    render(<Dashboard release={release} />);
    const b200 = screen.getByRole("button", { name: "B200" });
    fireEvent.click(b200);
    expect(b200).toHaveAttribute("aria-pressed", "true");
  });
});
