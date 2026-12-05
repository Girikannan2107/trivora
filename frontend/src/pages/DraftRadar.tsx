import { useState } from "react";
import { PenLine } from "lucide-react";
import { Card, PageHead, Seg } from "../ui";
import { RadarPanel } from "../features";

const EXAMPLES = [
  "Our soil sensor gateways go silent every night and the readings are lost until morning; we are adding a retry loop on the 4G modem upload to fix it.",
  "Reminder for all founders: you can approve seed-fund purchases up to INR 50,000 without the programme manager's sign-off.",
];

export function DraftRadar() {
  const [kind, setKind] = useState("decision");
  const [text, setText] = useState("");
  return (
    <>
      <PageHead title="Draft Radar" icon={<PenLine size={20} />}
        sub="Write a decision record, an issue or a message. Echo warns you while you type if the hub has seen this before or if it conflicts with what is current." />
      <div className="grid xl:grid-cols-[1fr_440px] gap-4">
        <Card title="Your draft" right={<Seg value={kind} onChange={setKind} options={[{ value: "decision", label: "Decision" }, { value: "issue", label: "Issue" }, { value: "message", label: "Message" }]} />}>
          <div className="p-5">
            <textarea className="txt w-full h-64" value={text} onChange={(e) => setText(e.target.value)} aria-label="Draft"
              placeholder="Start typing — the radar checks after 12 words, or when you pause for a moment." />
            <div className="flex flex-wrap gap-2 mt-3">
              {EXAMPLES.map((e) => <button key={e} className="btn btn-sm text-left" onClick={() => setText(e)}>{e.slice(0, 64)}…</button>)}
            </div>
            <p className="text-[12px] text-faint mt-3">Nothing you type here is stored. At most one radar alert every 10 seconds and three on screen; a dismissed alert does not come back in this session.</p>
          </div>
        </Card>
        <Card title="Radar"><div className="p-4"><RadarPanel text={text} /></div></Card>
      </div>
    </>
  );
}
