import type { CheckResult } from "@/lib/release";
import { StatusIcon } from "./StatusIcon";

const ORDER = { fail: 0, warn: 1, pass: 2 } as const;

export function checkCounts(checks: CheckResult[]) {
  return {
    pass: checks.filter((c) => c.status === "pass").length,
    warn: checks.filter((c) => c.status === "warn").length,
    reviewed: checks.filter((c) => c.status === "warn" && c.acknowledged).length,
    fail: checks.filter((c) => c.status === "fail").length,
  };
}

export function ChecksPanel({ checks }: { checks: CheckResult[] }) {
  const sorted = [...checks].sort(
    (a, b) => ORDER[a.status] - ORDER[b.status] || a.id.localeCompare(b.id),
  );
  return (
    <ul className="checks">
      {sorted.map((c) => (
        <li key={c.id}>
          <StatusIcon status={c.status} acknowledged={Boolean(c.acknowledged)} />
          <span>
            <code>{c.id}</code>{" "}
            <span className="badge">
              {c.status === "warn" ? (c.acknowledged ? "warning, reviewed" : "warning") : c.status === "pass" ? "passed" : "failed"}
            </span>
          </span>
          <span className="msg">
            {c.message}
            {c.acknowledged && (
              <>
                <br />
                Reviewed: {c.acknowledged}
              </>
            )}
          </span>
        </li>
      ))}
    </ul>
  );
}
