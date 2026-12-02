import { formatDate, formatInput } from "@/lib/format";
import type { InputValue, Release } from "@/lib/release";

function SourceCell({ input }: { input: InputValue }) {
  return (
    <>
      {input.sources.map((s, i) => (
        <div key={i} style={{ marginBottom: 6 }}>
          {s.url ? (
            <a href={s.url} target="_blank" rel="noreferrer">
              {s.title}
            </a>
          ) : (
            <span>{s.title}</span>
          )}
          {s.accessed && <span className="source-note"> · checked {formatDate(s.accessed)}</span>}
          {s.note && <div className="source-note">{s.note}</div>}
        </div>
      ))}
      {input.observations && input.derive && (
        <details>
          <summary className="source-note">
            {input.derive.op} of {input.observations.length} observations
          </summary>
          <div className="source-note num">
            {input.observations.map((o) => `${o.label}: ${o.value}`).join(" · ")}
          </div>
        </details>
      )}
    </>
  );
}

function Row({ name, input }: { name: string; input: InputValue }) {
  return (
    <tr>
      <td>{name}</td>
      <td className="r num" style={{ whiteSpace: "nowrap" }}>
        {formatInput(input.value, input.unit)}
        {input.range && (
          <div className="source-note">
            {formatInput(input.range[0], input.unit)} – {formatInput(input.range[1], input.unit)}
          </div>
        )}
      </td>
      <td>
        <span className="badge" data-kind={input.confidence}>
          {input.confidence}
        </span>
      </td>
      <td>
        <SourceCell input={input} />
      </td>
    </tr>
  );
}

export function InputsTable({ release }: { release: Release }) {
  const { global, systems } = release.inputs;
  return (
    <div className="table-wrap">
      <table>
        <thead>
          <tr>
            <th>Input</th>
            <th className="r">Value (range)</th>
            <th>Confidence</th>
            <th>Source</th>
          </tr>
        </thead>
        <tbody>
          {Object.entries(global).map(([key, input]) => (
            <Row key={key} name={input.label} input={input} />
          ))}
          {Object.entries(systems).flatMap(([id, s]) => [
            <Row key={`${id}-price`} name={`${s.name}: price`} input={s.fields.system_price_usd} />,
            <Row key={`${id}-power`} name={`${s.name}: power`} input={s.fields.system_power_kw} />,
          ])}
        </tbody>
      </table>
    </div>
  );
}
