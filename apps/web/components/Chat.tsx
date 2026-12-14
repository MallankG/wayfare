"use client";

import { useEffect, useRef, useState } from "react";

import { ArrowUp } from "lucide-react";

import { API, ApiError, sendMessage } from "@/lib/api";
import type { ChatMessage, RunEvent } from "@/lib/types";

import { Mark } from "./ui/brand";
import { Avatar, ErrorNote } from "./ui/kit";

type Props = {
  tripId: string;
  messages: ChatMessage[];
  activeRun: string | null;
  meId?: string | null;
  group?: boolean; // a room: Wayfare answers when mentioned
  remoteStep?: string | null; // progress of a run someone else started (from the room socket)
  typing?: string[];
  onTyping?: () => void;
  draft: string; // owned by the parent: Chat remounts when a run starts, typing must survive that
  setDraft: (text: string) => void;
  onRunFinished: () => void; // reload trip: server messages + itinerary are the source of truth
};

export default function Chat(props: Props) {
  const { tripId, messages, activeRun, meId, group, remoteStep, typing = [], onTyping, draft, setDraft, onRunFinished } =
    props;
  const [pending, setPending] = useState<ChatMessage[]>([]);
  const [step, setStep] = useState<string | null>(activeRun ? "Thinking" : null);
  const [run, setRun] = useState<string | null>(activeRun); // parent remounts Chat (key) when the server's active run changes
  const [error, setError] = useState<string | null>(null);
  const list = useRef<HTMLDivElement>(null);
  const lastTyping = useRef(0);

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
    list.current?.scrollTo({ top: list.current.scrollHeight, behavior: "smooth" }); // the list only, never the page
  }, [messages, pending, step, remoteStep]);

  async function send(text: string) {
    const t = text.trim();
    if (!t || run) return;
    setDraft("");
    setError(null);
    setPending([{ role: "user", text: t, member_id: meId }]);
    try {
      const { run_id } = await sendMessage(tripId, t);
      if (run_id) {
        setStep("Thinking");
        setRun(run_id);
      } else {
        setPending([]); // a message to the group, not to Wayfare
        onRunFinished();
      }
    } catch (e) {
      setPending([]);
      setError(e instanceof ApiError && e.status === 409 ? "Wayfare is still working on the last request…" : "Couldn't send that. Try again.");
    }
  }

  const all = [...messages, ...pending];
  const lastAssistant = [...messages].reverse().find((m) => m.role === "assistant");
  const mine = (m: ChatMessage) => m.role === "user" && (!group || !m.member_id || m.member_id === meId);
  const shownStep = step ?? remoteStep ?? null;
  const working = !!shownStep;
  const author = (m: ChatMessage) => (m.role === "assistant" ? "Wayfare" : m.author || "Someone");

  return (
    <section className="flex h-full min-h-0 flex-col border-r border-line bg-paper" aria-label="Chat with Wayfare">
      <header className="flex items-center gap-3 border-b border-line px-4 py-3">
        <span className={`rounded-full ${working ? "thinking-halo" : ""}`}>
          <Mark size={36} />
        </span>
        <div className="min-w-0 flex-1">
          <p className="truncate text-[15px] font-semibold leading-tight">Wayfare</p>
          <p className="truncate text-xs leading-snug text-gray-70">
            {working ? `${shownStep}…` : group ? "Group chat · mention @wayfare to ask" : "Your trip's travel agents"}
          </p>
        </div>
      </header>

      <div ref={list} className="min-h-0 flex-1 overflow-y-auto overscroll-contain px-4 py-4" aria-live="polite">
        {all.map((m, i) => {
          const prev = all[i - 1];
          const sameAsPrev = !!prev && mine(prev) === mine(m) && author(prev) === author(m);
          if (mine(m))
            return (
              <div key={m.id ?? `p${i}`} className={`flex justify-end ${sameAsPrev ? "pt-1" : "pt-3"}`}>
                <p
                  className="bubble-in w-fit max-w-[85%] whitespace-pre-wrap rounded-3xl rounded-br-md bg-harbor px-4 py-2.5 text-[15px] leading-snug text-paper"
                  style={{ "--bubble-origin": "bottom right" } as React.CSSProperties}
                >
                  {m.text}
                </p>
              </div>
            );
          return (
            <div key={m.id ?? `p${i}`} className={sameAsPrev ? "pt-1" : "pt-3"}>
              {!sameAsPrev && group && <p className="mb-1 pl-[2.625rem] text-xs text-gray-70">{author(m)}</p>}
              <div className="flex items-end gap-2.5">
                {sameAsPrev ? (
                  <span aria-hidden className="size-7 shrink-0" />
                ) : m.role === "assistant" ? (
                  <Mark size={28} />
                ) : (
                  <Avatar name={author(m)} className="size-7 text-[11px]" />
                )}
                <div className="max-w-[85%]" style={{ "--bubble-origin": "bottom left" } as React.CSSProperties}>
                  {m.error ? (
                    <p className="bubble-in flex items-start gap-2 rounded-3xl rounded-bl-md border border-line px-4 py-2.5 text-[15px] leading-snug">
                      <span aria-hidden className="mt-2 size-2 shrink-0 rounded-full bg-mark-red" />
                      <span className="whitespace-pre-wrap">{m.text}</span>
                    </p>
                  ) : (
                    <p className="bubble-in w-fit whitespace-pre-wrap rounded-3xl rounded-bl-md bg-wash px-4 py-2.5 text-[15px] leading-snug">
                      {m.text}
                    </p>
                  )}
                </div>
              </div>
            </div>
          );
        })}
        {working && (
          <div role="status" className="rise-in flex items-center gap-2.5 pt-3">
            <span aria-hidden className="size-7 shrink-0" />
            <span className="inline-flex items-center gap-2 rounded-3xl rounded-bl-md bg-wash px-3.5 py-2.5">
              <span className="flex gap-1" aria-hidden>
                {[0, 1, 2].map((d) => (
                  <span key={d} className="dot-pulse size-1.5 rounded-full bg-gray-70" style={{ animationDelay: `${d * 0.16}s` }} />
                ))}
              </span>
              <span className="text-[13px] text-gray-70">{shownStep}</span>
            </span>
          </div>
        )}
        {typing.length > 0 && (
          <p className="rise-in pl-[2.625rem] pt-2 text-xs text-gray-70">{typing.join(", ")} {typing.length > 1 ? "are" : "is"} typing…</p>
        )}
      </div>

      <div className="border-t border-line p-3">
        {!run && lastAssistant?.quick_replies && lastAssistant.quick_replies.length > 0 && (
          <div className="-mx-3 mb-2.5 flex snap-x scroll-px-3 gap-2 overflow-x-auto px-3 pb-1 [scrollbar-width:none] [&::-webkit-scrollbar]:hidden">
            {lastAssistant.quick_replies.map((q, i) => (
              <button key={q} type="button" onClick={() => send(group ? `@wayfare ${q}` : q)}
                style={{ animationDelay: `${i * 60}ms` }}
                className="chip-in shrink-0 snap-start rounded-full border border-line bg-paper px-3.5 py-2 text-left text-sm transition-[border-color,transform] hover:-translate-y-px hover:border-ink active:translate-y-0">
                {q}
              </button>
            ))}
          </div>
        )}
        {error && <div className="mb-2"><ErrorNote>{error}</ErrorNote></div>}
        <form
          className="composer flex items-end gap-2 rounded-[26px] bg-wash p-1.5 pl-4"
          onSubmit={(e) => {
            e.preventDefault();
            send(draft);
          }}
        >
          <textarea
            value={draft}
            onChange={(e) => {
              setDraft(e.target.value);
              if (onTyping && Date.now() - lastTyping.current > 2500) {
                lastTyping.current = Date.now();
                onTyping();
              }
            }}
            onKeyDown={(e) => {
              if (e.key === "Enter" && !e.shiftKey) {
                e.preventDefault();
                send(draft);
              }
            }}
            rows={1}
            maxLength={4000}
            placeholder={run ? "Wayfare is working…" : group ? "Message the group, or @wayfare to ask" : "Where to? Or: “make day 2 slower”"}
            aria-label="Message"
            className="max-h-32 min-h-10 flex-1 resize-none self-center bg-transparent py-2 text-[15px] leading-snug placeholder:text-gray-70 focus:outline-none"
          />
          <button type="submit" disabled={!!run || !draft.trim()} aria-label="Send"
            className="send-key grid size-10 shrink-0 place-items-center rounded-full bg-harbor text-paper hover:bg-harbor-20 disabled:bg-gray-30 disabled:text-paper">
            <ArrowUp className="size-5" strokeWidth={2.5} />
          </button>
        </form>
      </div>
    </section>
  );
}
