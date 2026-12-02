import type { Status } from "@/lib/release";

/** Status always carries an icon and a label, never color alone. */
export function StatusIcon({ status, acknowledged }: { status: Status; acknowledged?: boolean }) {
  if (status === "pass") {
    return (
      <svg className="status-icon" viewBox="0 0 16 16" role="img" aria-label="passed">
        <circle cx="8" cy="8" r="7" fill="var(--good)" />
        <path d="M4.8 8.2l2.2 2.2 4.2-4.6" stroke="#fff" strokeWidth="1.8" fill="none" strokeLinecap="round" strokeLinejoin="round" />
      </svg>
    );
  }
  if (status === "warn") {
    return (
      <svg
        className="status-icon"
        viewBox="0 0 16 16"
        role="img"
        aria-label={acknowledged ? "warning, reviewed" : "warning"}
      >
        <path d="M8 1.5l7 12.5H1z" fill="var(--warning)" />
        <path d="M8 6v4" stroke="#0b0b0b" strokeWidth="1.6" strokeLinecap="round" />
        <circle cx="8" cy="12" r="0.9" fill="#0b0b0b" />
      </svg>
    );
  }
  return (
    <svg className="status-icon" viewBox="0 0 16 16" role="img" aria-label="failed">
      <circle cx="8" cy="8" r="7" fill="var(--critical)" />
      <path d="M5.5 5.5l5 5m0-5l-5 5" stroke="#fff" strokeWidth="1.8" strokeLinecap="round" />
    </svg>
  );
}
