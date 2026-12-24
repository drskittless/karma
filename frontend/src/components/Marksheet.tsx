import type { Report } from "../lib/api";
import { DECISION_LABEL, marks, pct, questionMarkText, STATE_LABEL } from "../lib/format";

function Bar({ value }: { value: number | null }) {
  const v = Math.max(0, Math.min(100, value ?? 0));
  return (
    <div className="h-2.5 w-40 overflow-hidden rounded bg-slate-200" role="meter" aria-valuemin={0} aria-valuemax={100} aria-valuenow={v}>
      <div className="h-full bg-indigo-600" style={{ width: `${v}%` }} />
    </div>
  );
}

export default function Marksheet({ report }: { report: Report }) {
  return (
    <article className="mx-auto max-w-4xl rounded-lg border border-slate-200 bg-white p-8 shadow-sm print:border-0 print:shadow-none">
      <header className="mb-6 border-b border-slate-200 pb-4">
        <p className="text-xs uppercase tracking-wider text-slate-500">Rubrica · Evaluation report · {report.demo ? "DEMO (synthetic material)" : "pilot"}</p>
        <h1 className="text-2xl font-bold text-slate-900">Marksheet — booklet {report.booklet_id}</h1>
        <p className="text-sm text-slate-600">{report.exam_title} · {report.set_id} · scheme {report.scheme_version}</p>
      </header>

      <section className="mb-6">
        <h2 className="mb-2 text-sm font-semibold uppercase text-slate-500">Summary</h2>
        <table className="w-full text-sm">
          <tbody>
            {report.sections.map((s) => (
              <tr key={s.section} className="border-b border-slate-100">
                <td className="py-1.5">{s.section === "All questions" ? s.section : `Section ${s.section}`}</td>
                <td className="text-right font-mono">{marks(s.marks)}/{marks(s.max_marks)}</td>
                <td className="px-4"><Bar value={s.percentage} /></td>
                <td className="text-right">{pct(s.percentage)}</td>
              </tr>
            ))}
            <tr className="font-semibold">
              <td className="py-2">TOTAL</td>
              <td className="text-right font-mono" data-testid="total">{marks(report.total)}/{marks(report.max_total)}</td>
              <td />
              <td className="text-right">{pct(report.percentage)}</td>
            </tr>
          </tbody>
        </table>
      </section>

      <section className="mb-6">
        <h2 className="mb-2 text-sm font-semibold uppercase text-slate-500">Question-wise evaluation</h2>
        <div className="space-y-3">
          {report.questions.map((q) => (
            <div key={q.question_id} className="rounded border border-slate-200 p-3 break-inside-avoid">
              <div className="flex justify-between text-sm">
                <span className="font-medium">{q.question_id} {q.title && <span className="font-normal text-slate-500">— {q.title}</span>}</span>
                <span className="font-mono">{questionMarkText(q.state, q.marks, q.max_marks)}</span>
              </div>
              <p className="text-xs text-slate-500">{STATE_LABEL[q.state]}{q.option_id ? ` · option ${q.option_id}` : ""}{q.excluded_options.length ? ` · not marked: ${q.excluded_options.join(", ")}` : ""}</p>
              {q.transcription && <p className="mt-1 whitespace-pre-wrap rounded bg-slate-50 px-2 py-1 text-xs text-slate-700"><span className="font-medium">Teacher-confirmed answer text:</span> {q.transcription}</p>}
              {q.steps.length > 0 && (
                <ul className="mt-2 space-y-1 text-sm">
                  {q.steps.map((s) => (
                    <li key={s.step_id}>
                      <div className="flex justify-between gap-2">
                        <span>{s.decision === "award" ? "✓" : s.decision === "no_award" ? "✗" : "•"} {s.description}</span>
                        <span className="shrink-0 text-xs text-slate-600">{s.decision ? DECISION_LABEL[s.decision] : "—"} · {s.awarded !== undefined ? `${marks(s.awarded)}/` : ""}{marks(s.marks)}</span>
                      </div>
                      {s.justification && <p className="pl-4 text-xs text-slate-500">{s.justification}</p>}
                    </li>
                  ))}
                </ul>
              )}
            </div>
          ))}
        </div>
      </section>

      <footer className="border-t border-slate-200 pt-3 text-xs text-slate-500">
        <p>Signed off by <b>{report.signed_by}</b> on {new Date(report.signed_at).toLocaleString()}.</p>
        <p>{report.note}</p>
        {report.documents && <p className="font-mono">Documents: {Object.entries(report.documents).map(([k, d]) => `${k.replace("_", " ")} ${d ? d.doc_id.slice(0, 12) : "—"}`).join(" · ")}</p>}
        <p className="font-mono">Receipt {report.receipt_token} · scheme fingerprint {report.scheme_fingerprint.slice(0, 16)}…</p>
      </footer>
    </article>
  );
}
