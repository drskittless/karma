import { useEffect, useState, type FormEvent } from "react";
import { api, type TryQuestion, type TryResult } from "../lib/api";
import { can, useAuth } from "../lib/auth";
import { pct } from "../lib/format";
import { Button, Card, Chip, ErrorBanner, Field, inputCls, Notice } from "../components/ui";

type Kind = "maths_value" | "mcq";
interface StepForm { description: string; marks: string; accepted: string }
interface Form { kind: Kind; text: string; steps: StepForm[] }

// Made-up questions only: never real papers or student answers.
const EXAMPLES: { name: string; form: Form }[] = [
  { name: "Multiple choice: prime number", form: { kind: "mcq", text: "Which of these is a prime number? (A) 21 (B) 23 (C) 25 (D) 27",
    steps: [{ description: "Correct option", marks: "1", accepted: "B; 23" }] } },
  { name: "Fractions: add two fractions", form: { kind: "maths_value", text: "Work out 3/4 + 5/6.",
    steps: [{ description: "Correct sum", marks: "2", accepted: "19/12" }] } },
  { name: "Algebra: solve an equation", form: { kind: "maths_value", text: "Solve 3x + 7 = 22.",
    steps: [{ description: "Value of x", marks: "2", accepted: "5" }] } },
  { name: "Units: area of a rectangle", form: { kind: "maths_value", text: "Find the area of a rectangle 12.5 cm long and 8 cm wide.",
    steps: [{ description: "Area", marks: "2", accepted: "100; 100 cm^2" }] } },
  { name: "Two steps: interest and amount", form: { kind: "maths_value", text: "Find the simple interest on 5000 at 8% a year for 3 years, and the total amount.",
    steps: [{ description: "Interest", marks: "1", accepted: "1200" }, { description: "Amount", marks: "1", accepted: "6200" }] } },
];
const EMPTY: Form = { kind: "maths_value", text: "", steps: [{ description: "Answer", marks: "1", accepted: "" }] };
const MAX_BYTES = 20 * 1024 * 1024;

// Exact sum of "2", "0.5" and "1/2" as a fraction string; null when a mark is not written like that.
export function totalMarks(values: string[]): string | null {
  const gcd = (a: number, b: number): number => (b ? gcd(b, a % b) : a);
  let n = 0, d = 1;
  for (const v of values) {
    const m = /^(\d{1,4})(?:\.(\d{1,2})|\/([1-9]\d{0,2}))?$/.exec(v.trim());
    if (!m) return null;
    const den = m[3] ? Number(m[3]) : 10 ** (m[2]?.length ?? 0);
    const num = m[3] ? Number(m[1]) : Number(m[1] + (m[2] ?? ""));
    if (num === 0) return null;
    [n, d] = [n * den + num * d, d * den];
    const g = gcd(n, d);
    [n, d] = [n / g, d / g];
  }
  return d === 1 ? String(n) : `${n}/${d}`;
}

function base64(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const r = new FileReader();
    r.onload = () => resolve(String(r.result).split(",")[1] ?? "");
    r.onerror = () => reject(new Error("the photo could not be opened"));
    r.readAsDataURL(file);
  });
}

export default function TryQuestionPage() {
  const { user } = useAuth();
  const [form, setForm] = useState<Form>(EXAMPLES[0].form);
  const [example, setExample] = useState("0");
  const [photo, setPhoto] = useState<File | null>(null);
  const [preview, setPreview] = useState("");
  const [result, setResult] = useState<TryResult | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (!photo) { setPreview(""); return; }
    const url = URL.createObjectURL(photo);
    setPreview(url);
    return () => URL.revokeObjectURL(url);
  }, [photo]);

  if (!can(user, "review_answers")) return <Notice tone="warn">Only teachers and administrators can use this page.</Notice>;

  // A result belongs to one question and one photo: any change clears it.
  const change = (next: Form) => { setForm(next); setResult(null); setError(null); };
  const setStep = (i: number, part: Partial<StepForm>) => change({ ...form, steps: form.steps.map((s, j) => (j === i ? { ...s, ...part } : s)) });
  const total = totalMarks(form.steps.map((s) => s.marks));

  const pickPhoto = (f: File | null) => {
    setResult(null);
    const bad = f && (!["image/png", "image/jpeg"].includes(f.type) ? "Use a PNG or JPEG photo." : f.size > MAX_BYTES ? "The photo is larger than 20 MB." : null);
    setError(bad || null);
    setPhoto(bad ? null : f);
  };

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    if (!photo || !total) return;
    setBusy(true); setError(null); setResult(null);
    try {
      const body: TryQuestion = {
        question_id: "TRY", subject: "maths", question_text: form.text, max_marks: total, answer_image: await base64(photo),
        steps: form.steps.map((s, i) => ({ id: `S${i + 1}`, description: s.description, marks: s.marks.trim(), kind: form.kind,
          accepted: s.accepted.split(";").map((a) => a.trim()).filter(Boolean) })),
      };
      setResult(await api.markQuestion(body));
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="space-y-4">
      <div>
        <h1 className="text-xl font-semibold text-slate-900">Try one question</h1>
        <p className="text-sm text-slate-600">Upload a photo of one answer to see what Rubrica reads and how it would mark it. Nothing is saved, and marks here are provisional.</p>
      </div>
      <ErrorBanner error={error} onClose={() => setError(null)} />
      <div className="grid gap-4 lg:grid-cols-2">
        <Card title="Question and answer">
          <form onSubmit={submit}>
            <fieldset disabled={busy} className="space-y-3">
              <Field label="Start from">
                <select className={inputCls} value={example} onChange={(e) => {
                  setExample(e.target.value);
                  change(e.target.value === "" ? EMPTY : EXAMPLES[Number(e.target.value)].form);
                }}>
                  {EXAMPLES.map((x, i) => <option key={x.name} value={i}>{x.name}</option>)}
                  <option value="">My own question</option>
                </select>
              </Field>
              <Field label="Question"><textarea required maxLength={20000} rows={3} className={inputCls} value={form.text} onChange={(e) => change({ ...form, text: e.target.value })} /></Field>
              <Field label="Type of answer">
                <select className={inputCls} value={form.kind} onChange={(e) => {
                  const kind = e.target.value as Kind;
                  change({ ...form, kind, steps: kind === "mcq" ? form.steps.slice(0, 1) : form.steps });
                }}>
                  <option value="maths_value">Maths with a number answer</option>
                  <option value="mcq">Multiple choice</option>
                </select>
              </Field>
              {form.steps.map((s, i) => (
                <div key={i} className="grid grid-cols-[1fr_5rem] gap-2 rounded-md border border-slate-200 p-3">
                  <Field label={`Step ${i + 1}`}><input required maxLength={1024} className={inputCls} value={s.description} onChange={(e) => setStep(i, { description: e.target.value })} /></Field>
                  <Field label="Marks"><input required className={inputCls} value={s.marks} onChange={(e) => setStep(i, { marks: e.target.value })} /></Field>
                  <Field label={form.kind === "mcq" ? "Correct letter; its value" : "Accepted answers"}>
                    <input required className={inputCls} value={s.accepted} onChange={(e) => setStep(i, { accepted: e.target.value })} />
                  </Field>
                  {form.steps.length > 1 && <Button type="button" tone="ghost" className="self-end" onClick={() => change({ ...form, steps: form.steps.filter((_, j) => j !== i) })}>Remove</Button>}
                </div>
              ))}
              <p className="text-xs text-slate-500">
                {form.kind === "mcq" ? "Write the letter first, then the option’s value if students may write it too: B; 23" : "Separate answers with a semicolon. Include the unit to have it checked: 100; 100 cm^2"}
              </p>
              {form.kind === "maths_value" && form.steps.length < 8 && (
                <Button type="button" tone="secondary" onClick={() => change({ ...form, steps: [...form.steps, { description: "", marks: "1", accepted: "" }] })}>Add a step</Button>
              )}
              <Field label="Photo of the answer (PNG or JPEG, up to 20 MB)">
                <input type="file" accept="image/png,image/jpeg" className="block w-full text-sm file:mr-3 file:rounded-md file:border file:border-solid file:border-slate-300 file:bg-white file:px-3 file:py-1.5 file:text-slate-800" onChange={(e) => pickPhoto(e.target.files?.[0] ?? null)} />
              </Field>
              {preview && <img src={preview} alt="The answer to be marked" className="max-h-80 rounded border border-slate-200" />}
              {!total && <p className="text-sm text-rose-700">Write marks as 2, 0.5 or 1/2.</p>}
              <Button type="submit" disabled={busy || !photo || !total}>{busy ? "Reading the answer…" : "Mark this answer"}</Button>
              {busy && <p role="status" className="text-sm text-slate-600">This can take a minute or more, and longer the first time.</p>}
            </fieldset>
          </form>
        </Card>
        <Card title="Result"><div aria-live="polite">{result ? <Result r={result} steps={form.steps} /> : <p className="text-sm text-slate-500">{busy ? "Working…" : "The result will appear here."}</p>}</div></Card>
      </div>
    </div>
  );
}

// The maths reader wraps every line in \[ … \]; the marks are noise for a teacher.
const plain = (text: string) => text.replace(/^\s*\\\[\s*|\s*\\\]\s*$/g, "");

function Result({ r, steps }: { r: TryResult; steps: StepForm[] }) {
  const auto = r.route === "auto", showMarks = auto || !!r.suggested_marks;
  return (
    <div className="space-y-4 text-sm">
      <div className="flex flex-wrap items-center gap-3">
        <span className="text-3xl font-semibold text-slate-900">{auto ? r.marks : "—"} <span className="text-lg text-slate-500">/ {r.max_marks}</span></span>
        <Chip className={auto ? "bg-emerald-100 text-emerald-800" : "bg-amber-100 text-amber-800"}>{auto ? "Marked by Rubrica" : "Goes to a teacher"}</Chip>
        <span className="text-slate-600">Confidence {pct(Math.floor(r.confidence * 1000) / 10)}</span>
      </div>
      {r.suggested_marks && <Notice>Suggested for the teacher: {r.suggested_marks} / {r.max_marks}. This is not a mark.</Notice>}
      <p className="text-slate-700">{r.reason}</p>
      {r.steps.length > 0 && (
        <table className="w-full text-left">
          <thead><tr className="border-b border-slate-200 text-slate-500"><th className="py-1 pr-3 font-medium">Step</th>{showMarks && <th className="pr-3 font-medium">{auto ? "Marks" : "Suggested"}</th>}<th className="font-medium">What was found</th></tr></thead>
          <tbody>
            {r.steps.map((s) => (
              <tr key={s.step} className="border-b border-slate-100 align-top">
                <td className="py-1.5 pr-3">{steps[Number(s.step.slice(1)) - 1]?.description ?? s.step}</td>
                {showMarks && <td className="py-1.5 pr-3">{auto ? s.awarded : s.suggested}</td>}
                <td className="break-all py-1.5">{s.evidence_text}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      <div>
        <h3 className="mb-1 font-medium text-slate-800">What Rubrica read</h3>
        {r.lines_read.length === 0 ? <p className="text-slate-500">Nothing could be read.</p> : (
          <ol className="space-y-1">
            {r.lines_read.map((l, i) => <li key={i} className="flex justify-between gap-3"><code className="break-all">{plain(l.text)}</code><span className="shrink-0 text-slate-500">{pct(Math.floor(l.confidence * 1000) / 10)}</span></li>)}
          </ol>
        )}
      </div>
      <p className="text-xs text-slate-500">Provisional. Confidence is the reader’s own and has not been checked against teachers’ marks.</p>
    </div>
  );
}
