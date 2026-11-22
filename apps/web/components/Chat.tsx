"use client";

import { useEffect, useRef, useState } from "react";

import { API, ApiError, sendMessage } from "@/lib/api";
import type { ChatMessage, RunEvent } from "@/lib/types";

type Props = {
  tripId: string;
  messages: ChatMessage[];
  activeRun: string | null;
  onRunFinished: () => void; // reload trip: server messages + itinerary are the source of truth
};

export default function Chat({ tripId, messages, activeRun, onRunFinished }: Props) {
  const [draft, setDraft] = useState("");
  const [pending, setPending] = useState<ChatMessage[]>([]);
  const [step, setStep] = useState<string | null>(activeRun ? "Thinking" : null);
  const [run, setRun] = useState<string | null>(activeRun); // parent remounts Chat (key) when the server's active run changes
  const [error, setError] = useState<string | null>(null);
  const bottom = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!run) return;
    const es = new EventSource(`${API}/runs/${run}/events`);
    es.onmessage = (m) => {
      const ev = JSON.parse(m.data) as RunEvent;
      if (ev.type === "progress") setStep(ev.step);
      else if (ev.type === "itinerary") onRunFinished();
      else if (ev.type === "done" || ev.type === "error") {
        es.close();
        setStep(null);
        setRun(null);
        setPending([]);
        onRunFinished();
      }
    };
    es.onerror = () => {
      // EventSource reconnects by itself; if the run is over the server closes cleanly and we reload.
      if (es.readyState === EventSource.CLOSED) {
        setStep(null);
        setRun(null);
        onRunFinished();
      }
    };
    return () => es.close();
  }, [run, onRunFinished]);

  useEffect(() => {
    bottom.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, pending, step]);

  async function send(text: string) {
    const t = text.trim();
    if (!t || run) return;
    setDraft("");
    setError(null);
    setPending([{ role: "user", text: t }]);
    try {
      const { run_id } = await sendMessage(tripId, t);
      setStep("Thinking");
      setRun(run_id);
    } catch (e) {
      setPending([]);
      setError(e instanceof ApiError && e.status === 409 ? "Still working on your last message…" : "Couldn't send that. Try again.");
    }
  }

  const all = [...messages, ...pending];
  const lastAssistant = [...messages].reverse().find((m) => m.role === "assistant");

  return (
    <section className="flex h-full min-h-0 flex-col border-r border-slate-200 bg-white" aria-label="Chat with Wayfare">
      <div className="min-h-0 flex-1 space-y-3 overflow-auto px-4 py-4" aria-live="polite">
        {all.map((m, i) => (
          <div key={m.id ?? `p${i}`} className={m.role === "user" ? "flex justify-end" : "flex"}>
            <div
              className={`max-w-[85%] whitespace-pre-wrap rounded-2xl px-3.5 py-2 text-sm leading-relaxed ${
                m.role === "user" ? "rounded-br-sm bg-indigo-600 text-white" : m.error ? "bg-rose-50 text-rose-800" : "rounded-bl-sm bg-slate-100 text-slate-800"
              }`}
            >
              {m.text}
            </div>
          </div>
        ))}
        {step && (
          <div className="flex items-center gap-2 text-xs text-slate-500">
            <span className="h-2 w-2 animate-pulse rounded-full bg-indigo-500" />
            {step}…
          </div>
        )}
        <div ref={bottom} />
      </div>
      {!run && lastAssistant?.quick_replies && lastAssistant.quick_replies.length > 0 && (
        <div className="flex flex-wrap gap-2 px-4 pb-2">
          {lastAssistant.quick_replies.map((q) => (
            <button key={q} type="button" onClick={() => send(q)}
              className="rounded-full border border-indigo-200 bg-indigo-50 px-3 py-1 text-xs text-indigo-700 hover:bg-indigo-100">
              {q}
            </button>
          ))}
        </div>
      )}
      {error && <p className="px-4 pb-1 text-xs text-rose-600">{error}</p>}
      <form
        className="flex gap-2 border-t border-slate-200 p-3"
        onSubmit={(e) => {
          e.preventDefault();
          send(draft);
        }}
      >
        <textarea
          value={draft}
          onChange={(e) => setDraft(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter" && !e.shiftKey) {
              e.preventDefault();
              send(draft);
            }
          }}
          rows={2}
          maxLength={4000}
          placeholder={run ? "Wayfare is working…" : "Where to? Or: “make day 2 slower”"}
          aria-label="Message"
          className="flex-1 resize-none rounded-xl border border-slate-200 px-3 py-2 text-sm focus:border-indigo-300 focus:outline-none"
        />
        <button type="submit" disabled={!!run || !draft.trim()}
          className="self-end rounded-xl bg-indigo-600 px-4 py-2 text-sm font-medium text-white hover:bg-indigo-500 disabled:opacity-40">
          Send
        </button>
      </form>
    </section>
  );
}
