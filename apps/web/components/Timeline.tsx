"use client";

import { closestCenter, DndContext, type DragEndEvent, KeyboardSensor, PointerSensor, useSensor, useSensors } from "@dnd-kit/core";
import {
  arrayMove,
  SortableContext,
  sortableKeyboardCoordinates,
  useSortable,
  verticalListSortingStrategy,
} from "@dnd-kit/sortable";
import { CSS } from "@dnd-kit/utilities";
import { useEffect, useState } from "react";

import { searchPlaces } from "@/lib/api";
import { categoryIcon, hhmm, legMinutes, MODE_ICON, minutes, money } from "@/lib/format";
import type { Day, Leg, PatchOp, PlaceRef, Slot } from "@/lib/types";

type Props = {
  tripId: string;
  day: Day;
  dayIndex: number;
  dayCount: number;
  currency: string;
  readOnly?: boolean;
  highlight?: string | null;
  onHover?: (slotId: string | null) => void;
  onOp?: (op: PatchOp, optimistic?: Day) => void;
};

function LegLine({ leg, currency }: { leg: Leg; currency: string }) {
  const [open, setOpen] = useState(false);
  const rides = leg.steps.filter((s) => s.mode !== "WALK");
  return (
    <div className="ml-4 border-l-2 border-dashed border-slate-200 py-1.5 pl-5 text-xs text-slate-500">
      <button type="button" onClick={() => setOpen((v) => !v)} className="flex flex-wrap items-center gap-1.5 text-left">
        <span aria-hidden>{MODE_ICON[leg.mode]}</span>
        <span className="font-medium text-slate-600">{legMinutes(leg)} min</span>
        {rides.map((s, i) => (
          <span
            key={i}
            className="rounded px-1.5 py-0.5 font-semibold text-white"
            style={{ background: s.color ?? "#4f46e5" }}
          >
            {s.line ?? s.mode.toLowerCase()}
          </span>
        ))}
        {!!leg.cost && <span>· {money(leg.cost, currency)}</span>}
        <span className="text-slate-400">· {leg.why}</span>
      </button>
      {open && rides.length > 0 && (
        <ol className="mt-1.5 space-y-0.5">
          {leg.steps.map((s, i) => (
            <li key={i}>
              {s.mode === "WALK" ? "Walk" : `${s.line ?? s.mode} from ${s.from_name}`} to {s.to_name}
              {s.depart ? ` · ${s.depart.slice(11, 16)}` : ""} · {s.duration_min} min
            </li>
          ))}
        </ol>
      )}
    </div>
  );
}

function SlotCard(props: Props & { slot: Slot; index: number }) {
  const { slot, readOnly, onOp, currency, dayIndex, dayCount, highlight, onHover } = props;
  const { attributes, listeners, setNodeRef, transform, transition, isDragging } = useSortable({
    id: slot.id,
    disabled: readOnly,
  });
  const [editingNotes, setEditingNotes] = useState(false);
  const [notes, setNotes] = useState(slot.notes ?? "");
  const place = slot.place;
  const duration = minutes(slot.start, slot.end);

  return (
    <li
      ref={setNodeRef}
      style={{ transform: CSS.Transform.toString(transform), transition }}
      className={isDragging ? "relative z-10 opacity-80" : ""}
      onMouseEnter={() => onHover?.(slot.id)}
      onMouseLeave={() => onHover?.(null)}
    >
      {slot.leg_in && legMinutes(slot.leg_in) > 1 && <LegLine leg={slot.leg_in} currency={currency} />}
      <div
        id={`slot-${slot.id}`}
        className={`group rounded-xl border bg-white p-3 shadow-sm transition ${
          highlight === slot.id ? "border-indigo-400 ring-2 ring-indigo-100" : "border-slate-200"
        } ${slot.warnings.length ? "border-l-4 border-l-amber-400" : ""}`}
      >
        <div className="flex items-start gap-3">
          {!readOnly && (
            <button
              type="button"
              {...attributes}
              {...listeners}
              aria-label={`Drag ${place?.name ?? "stop"} to reorder`}
              className="mt-0.5 cursor-grab touch-none text-slate-300 hover:text-slate-500"
            >
              ⋮⋮
            </button>
          )}
          <div className="w-24 shrink-0 text-sm tabular-nums">
            {readOnly ? (
              <span className="font-semibold text-slate-900">{hhmm(slot.start)}</span>
            ) : (
              <input
                type="time"
                aria-label="Start no earlier than"
                defaultValue={hhmm(slot.start)}
                key={slot.start}
                onBlur={(e) =>
                  e.target.value &&
                  e.target.value !== hhmm(slot.start) &&
                  onOp?.({ type: "update_slot", slot_id: slot.id, pinned_start: `${e.target.value}:00` })
                }
                className="w-full rounded border border-transparent bg-transparent font-semibold text-slate-900 hover:border-slate-200 focus:border-indigo-300 focus:outline-none"
              />
            )}
            <div className="text-xs text-slate-400">until {hhmm(slot.end)}</div>
            {slot.pinned_start && !readOnly && (
              <button
                type="button"
                onClick={() => onOp?.({ type: "update_slot", slot_id: slot.id, clear_pin: true })}
                className="text-[11px] text-indigo-500 hover:underline"
              >
                📌 unpin
              </button>
            )}
          </div>
          <div className="min-w-0 flex-1">
            <div className="flex flex-wrap items-center gap-2">
              <span aria-hidden>{categoryIcon(place?.category ?? "", slot.kind)}</span>
              {place ? (
                <a
                  href={`https://www.openstreetmap.org/${place.place_id.replace("osm:", "")}`}
                  target="_blank"
                  rel="noreferrer"
                  className="font-semibold text-slate-900 hover:underline"
                >
                  {place.name}
                </a>
              ) : (
                <span className="font-semibold">{slot.kind}</span>
              )}
              {slot.source === "must_visit" && (
                <span className="rounded-full bg-amber-100 px-2 py-0.5 text-[11px] font-medium text-amber-800">must-visit</span>
              )}
              {slot.source === "user_edit" && (
                <span className="rounded-full bg-sky-100 px-2 py-0.5 text-[11px] font-medium text-sky-800">added by you</span>
              )}
              {slot.locked && <span title="Locked: the agent won't move it">🔒</span>}
              <span className="ml-auto text-sm text-slate-600">
                {money(slot.cost, currency)}
                {slot.cost_is_estimate && slot.cost ? <span className="text-slate-400"> est.</span> : null}
              </span>
            </div>
            {slot.description && <p className="mt-1 text-sm text-slate-600">{slot.description}</p>}
            {slot.tips.length > 0 && (
              <ul className="mt-1 space-y-0.5 text-xs text-slate-500">
                {slot.tips.map((t, i) => (
                  <li key={i}>💡 {t}</li>
                ))}
              </ul>
            )}
            <div className="mt-1 flex flex-wrap gap-3 text-xs text-slate-400">
              {place?.opening_hours && <span>🕘 {place.opening_hours}</span>}
              {slot.booking && (
                <a href={slot.booking} target="_blank" rel="noreferrer" className="text-indigo-500 hover:underline">
                  Website / tickets
                </a>
              )}
            </div>
            {slot.warnings.map((w, i) => (
              <p key={i} className="mt-1 text-xs font-medium text-amber-700">
                ⚠ {w}
              </p>
            ))}
            {slot.notes && !editingNotes && <p className="mt-1 rounded bg-yellow-50 px-2 py-1 text-xs text-slate-700">📝 {slot.notes}</p>}
            {editingNotes && (
              <div className="mt-2 flex gap-2">
                <textarea
                  value={notes}
                  onChange={(e) => setNotes(e.target.value)}
                  rows={2}
                  maxLength={2000}
                  aria-label="Notes"
                  className="flex-1 rounded border border-slate-200 p-1.5 text-xs"
                />
                <button
                  type="button"
                  onClick={() => {
                    onOp?.({ type: "update_slot", slot_id: slot.id, notes });
                    setEditingNotes(false);
                  }}
                  className="self-end rounded bg-indigo-600 px-2 py-1 text-xs text-white"
                >
                  Save
                </button>
              </div>
            )}
            {!readOnly && (
              <div className="mt-2 flex flex-wrap items-center gap-1.5 text-xs text-slate-500 opacity-70 transition group-hover:opacity-100 focus-within:opacity-100">
                <span>{duration} min</span>
                <button type="button" aria-label="Shorter" className="rounded border px-1.5 hover:bg-slate-50"
                  onClick={() => onOp?.({ type: "update_slot", slot_id: slot.id, duration_min: Math.max(15, duration - 15) })}>
                  −15
                </button>
                <button type="button" aria-label="Longer" className="rounded border px-1.5 hover:bg-slate-50"
                  onClick={() => onOp?.({ type: "update_slot", slot_id: slot.id, duration_min: duration + 15 })}>
                  +15
                </button>
                <button type="button" className="rounded border px-1.5 hover:bg-slate-50" onClick={() => setEditingNotes((v) => !v)}>
                  📝 Note
                </button>
                <button type="button" className="rounded border px-1.5 hover:bg-slate-50"
                  onClick={() => onOp?.({ type: "lock_slot", slot_id: slot.id, locked: !slot.locked })}>
                  {slot.locked ? "🔓 Unlock" : "🔒 Lock"}
                </button>
                <select
                  aria-label="Move to day"
                  value=""
                  onChange={(e) => onOp?.({ type: "move_slot", slot_id: slot.id, to_day: Number(e.target.value), to_index: 99 })}
                  className="rounded border bg-white px-1"
                >
                  <option value="" disabled>
                    Move to…
                  </option>
                  {Array.from({ length: dayCount }, (_, i) => i)
                    .filter((i) => i !== dayIndex)
                    .map((i) => (
                      <option key={i} value={i}>
                        Day {i + 1}
                      </option>
                    ))}
                </select>
                <button type="button" disabled={slot.locked}
                  className="rounded border px-1.5 text-rose-600 hover:bg-rose-50 disabled:opacity-40"
                  onClick={() => onOp?.({ type: "remove_slot", slot_id: slot.id })}>
                  Remove
                </button>
              </div>
            )}
          </div>
        </div>
      </div>
    </li>
  );
}

function AddStop({ tripId, dayIndex, count, onOp }: { tripId: string; dayIndex: number; count: number; onOp?: Props["onOp"] }) {
  const [q, setQ] = useState("");
  const [results, setResults] = useState<PlaceRef[]>([]);
  const [open, setOpen] = useState(false);

  useEffect(() => {
    if (q.trim().length < 2) return;
    const t = setTimeout(() => {
      searchPlaces(tripId, q.trim(), dayIndex).then(setResults).catch(() => setResults([]));
    }, 300);
    return () => clearTimeout(t);
  }, [q, tripId, dayIndex]);

  if (!open)
    return (
      <button type="button" onClick={() => setOpen(true)}
        className="ml-4 mt-2 rounded-lg border border-dashed border-slate-300 px-3 py-1.5 text-sm text-slate-500 hover:border-indigo-300 hover:text-indigo-600">
        + Add a stop
      </button>
    );
  return (
    <div className="ml-4 mt-2 rounded-xl border border-slate-200 bg-white p-2 shadow-sm">
      <input autoFocus value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search a place or restaurant…"
        aria-label="Search a place" className="w-full rounded-lg border border-slate-200 px-3 py-1.5 text-sm focus:border-indigo-300 focus:outline-none" />
      <ul className="mt-1 max-h-56 overflow-auto">
        {(q.trim().length < 2 ? [] : results).map((p) => {
          const meal = ["restaurant", "cafe", "bar", "pub", "fast_food"].includes(p.category);
          return (
            <li key={p.place_id}>
              <button type="button"
                onClick={() => {
                  onOp?.({ type: "add_slot", day: dayIndex, index: count, place: p, kind: meal ? "meal" : "activity", duration_min: meal ? 75 : 60 });
                  setOpen(false);
                  setQ("");
                }}
                className="flex w-full items-center gap-2 rounded px-2 py-1.5 text-left text-sm hover:bg-slate-50">
                <span aria-hidden>{categoryIcon(p.category, meal ? "meal" : "activity")}</span>
                <span className="font-medium">{p.name}</span>
                <span className="text-xs text-slate-400">{p.category}</span>
              </button>
            </li>
          );
        })}
      </ul>
      <button type="button" onClick={() => setOpen(false)} className="mt-1 text-xs text-slate-400 hover:underline">
        Cancel
      </button>
    </div>
  );
}

export default function Timeline(props: Props) {
  const { day, readOnly, onOp, tripId, dayIndex } = props;
  const sensors = useSensors(useSensor(PointerSensor, { activationConstraint: { distance: 4 } }),
    useSensor(KeyboardSensor, { coordinateGetter: sortableKeyboardCoordinates }));

  function onDragEnd(e: DragEndEvent) {
    if (!e.over || e.active.id === e.over.id) return;
    const from = day.slots.findIndex((s) => s.id === e.active.id);
    const to = day.slots.findIndex((s) => s.id === e.over!.id);
    const optimistic = { ...day, slots: arrayMove(day.slots, from, to) };
    onOp?.({ type: "move_slot", slot_id: String(e.active.id), to_day: dayIndex, to_index: to }, optimistic);
  }

  return (
    <div>
      {day.slots.length === 0 && <p className="ml-4 text-sm text-slate-500">Travel day: nothing planned.</p>}
      <DndContext sensors={sensors} collisionDetection={closestCenter} onDragEnd={onDragEnd}>
        <SortableContext items={day.slots.map((s) => s.id)} strategy={verticalListSortingStrategy}>
          <ol className="space-y-0">
            {day.slots.map((s, i) => (
              <SlotCard key={s.id} {...props} slot={s} index={i} />
            ))}
          </ol>
        </SortableContext>
      </DndContext>
      {day.leg_home && legMinutes(day.leg_home) > 1 && (
        <div className="mt-1">
          <LegLine leg={day.leg_home} currency={props.currency} />
          <p className="ml-4 text-xs text-slate-400">🛏 back at the hotel by {day.leg_home.arrive.slice(11, 16)}</p>
        </div>
      )}
      {day.unscheduled.length > 0 && (
        <p className="ml-4 mt-2 text-xs text-amber-700">Didn&apos;t fit today: {day.unscheduled.join(", ")}</p>
      )}
      {!readOnly && <AddStop tripId={tripId} dayIndex={dayIndex} count={day.slots.length} onOp={onOp} />}
    </div>
  );
}
