import { useState } from "react";
import { api } from "../../api";
import type { PageProps } from "../../App";
import { Card, Chip, Empty, ErrorBox, fmtDate, Loading, PageHead, Seg, useAsync } from "../../ui";

export function SysLog(_: PageProps) {
  const [level, setLevel] = useState("");
  const { data, error, loading, reload } = useAsync(() => api.get(`/api/admin/syslog${level ? `?level=${level}` : ""}`), [level]);
  if (error) return <ErrorBox error={error} />;
  return (
    <div>
      <PageHead title="SysLog" sub="system events · pipeline, engines, sign-in lockouts" right={<><Seg value={level} onChange={setLevel} options={[{ value: "", label: "All" }, { value: "INFO", label: "Info" }, { value: "WARN", label: "Warnings" }, { value: "ERROR", label: "Errors" }]} /><button className="btn" onClick={reload}>Refresh</button></>} />
      <Card>
        {loading && !data ? <Loading /> : (
          <table className="w-full text-[13px]">
            <thead><tr><th className="th w-44">When</th><th className="th w-20">Level</th><th className="th w-28">Source</th><th className="th">Message</th></tr></thead>
            <tbody>{data.map((r: any) => (
              <tr key={r.id}><td className="td mono text-[12px] whitespace-nowrap">{fmtDate(r.at, true)}</td>
                <td className="td"><Chip tone={r.level === "ERROR" ? "red" : r.level === "WARN" ? "amber" : "grey"}>{r.level}</Chip></td>
                <td className="td mono text-[12px]">{r.source}</td><td className="td mono text-[12px] break-all">{r.message}</td></tr>
            ))}</tbody>
          </table>
        )}
        {data && !data.length && <Empty>No events.</Empty>}
      </Card>
    </div>
  );
}
