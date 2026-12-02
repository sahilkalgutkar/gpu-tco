import { Dashboard } from "@/components/Dashboard";
import { release } from "@/lib/release";

// Rendered at build time from data/release.json; the scenario sliders recompute in the browser.
export default function Page() {
  return <Dashboard release={release} />;
}
