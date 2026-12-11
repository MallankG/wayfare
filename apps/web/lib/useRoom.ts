"use client";

import { useEffect, useRef, useState } from "react";

import { API, getKey } from "./api";
import type { LiveEvent } from "./types";

/** The trip's live socket: presence, typing, progress of other people's runs, and "something changed" pings
 *  (the caller reloads the trip; the server stays the source of truth). Reconnects on its own. */
export function useRoom(tripId: string, enabled: boolean, onChange: () => void, sig?: string | null) {
  const [photosKey, setPhotosKey] = useState(0);
  const [presence, setPresence] = useState<{ id: string; name: string }[]>([]);
  const [typing, setTyping] = useState<Record<string, number>>({});
  const [remoteStep, setRemoteStep] = useState<string | null>(null);
  const [removed, setRemoved] = useState(false); // the organiser removed this member: their key no longer works
  const socket = useRef<WebSocket | null>(null);
  const changed = useRef(onChange);
  useEffect(() => {
    changed.current = onChange;
  }, [onChange]);

  useEffect(() => {
    if (!enabled) return;
    let closed = false;
    let retry: ReturnType<typeof setTimeout> | undefined;
    let reload: ReturnType<typeof setTimeout> | undefined;
    const connect = () => {
      const ws = new WebSocket(`${API.replace(/^http/, "ws")}/trips/${tripId}/ws`);
      socket.current = ws;
      ws.onopen = () => ws.send(JSON.stringify(sig ? { sig } : { token: getKey(tripId) }));
      ws.onmessage = (m) => {
        const ev = JSON.parse(m.data) as LiveEvent;
        if (ev.type === "presence") setPresence(ev.members);
        else if (ev.type === "typing") setTyping((t) => ({ ...t, [ev.name]: Date.now() }));
        else if (ev.type === "progress") setRemoteStep(ev.step);
        else if (ev.type === "photos") setPhotosKey((k) => k + 1); // only the scrapbook needs to reload
        else {
          if (ev.type === "done" || ev.type === "error") setRemoteStep(null);
          clearTimeout(reload);
          reload = setTimeout(() => changed.current(), 150); // coalesce bursts of events into one reload
        }
      };
      ws.onclose = (e) => {
        if (e.code === 4403) {
          setRemoved(true); // removed from the room: retrying would only be refused
          return;
        }
        if (e.code === 4401) return; // credentials refused: retrying can't fix that (a page reload explains it)
        if (!closed) retry = setTimeout(connect, 2000);
      };
    };
    connect();
    return () => {
      closed = true;
      clearTimeout(retry);
      clearTimeout(reload);
      socket.current?.close();
    };
  }, [tripId, enabled, sig]);

  // Typing indicators fade after a few seconds.
  useEffect(() => {
    if (!Object.keys(typing).length) return;
    const t = setTimeout(() => setTyping((cur) => Object.fromEntries(Object.entries(cur).filter(([, at]) => Date.now() - at < 3500))), 1000);
    return () => clearTimeout(t);
  }, [typing]);

  const sendTyping = () => socket.current?.readyState === WebSocket.OPEN && socket.current.send(JSON.stringify({ type: "typing" }));
  return { presence, typing: Object.keys(typing), remoteStep, sendTyping, photosKey, removed };
}
