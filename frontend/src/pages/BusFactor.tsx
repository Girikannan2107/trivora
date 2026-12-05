import { useState } from "react";
import { UserMinus } from "lucide-react";
import { api } from "../api";
import { Card, Chip, Empty, ErrorBox, Loading, PageHead, useAsync } from "../ui";
import { EvidenceList } from "../features";

const TONE: Record<string, "red" | "amber" | "green"> = { HIGH: "red", MEDIUM: "amber", LOW: "green" };

export function BusFactor() {
  const [q, setQ] = useState("");
  const { data, error, loading } = useAsync(() => api.get(`/api/busfactor?q=${encodeURIComponent(q)}`), [q]);
  return (
    <>
      <PageHead title="Bus Factor" icon={<UserMinus size={20} />}
        sub="Who actually knows each system and policy. A person counts as gone only when a document says they left." />
      <input className="inp w-[320px] mb-4" placeholder="Filter, e.g. investor CRM" value={q} onChange={(e) => setQ(e.target.value)} aria-label="Filter" />
      {error && <ErrorBox error={error} />}
      {loading && !data ? <Loading /> : (
        <Card>
          <table className="w-full text-[13px]">
            <thead><tr><th className="th">Unit</th><th className="th">Risk</th><th className="th">Bus factor</th><th className="th">Active</th><th className="th">Departed</th><th className="th">Used by</th><th className="th">Evidence</th></tr></thead>
            <tbody>{data?.items.map((r: any) => (
              <tr key={r.unit_id} className="align-top">
                <td className="td font-medium">{r.unit}<div className="text-[11.5px] text-faint">{r.unit_type}</div></td>
                <td className="td"><Chip tone={TONE[r.risk]}>{r.risk}</Chip>{r.raised_by_dependencies && <div className="text-[11px] text-faint mt-1">raised: used by 2+ projects</div>}</td>
                <td className="td text-[18px] font-semibold">{r.bus_factor}</td>
                <td className="td">{r.active_people.join(", ") || "—"}</td>
                <td className="td">{r.departed_people.join(", ") || "—"}</td>
                <td className="td">{r.dependent_projects.join(", ") || "—"}</td>
                <td className="td max-w-[360px]"><EvidenceList ev={r.evidence} /></td>
              </tr>
            ))}</tbody>
          </table>
          {data && !data.items.length && <Empty>No ownership is recorded in the documents you can read.</Empty>}
        </Card>
      )}
    </>
  );
}
