"use client";

import * as maplibregl from "maplibre-gl";
import "maplibre-gl/dist/maplibre-gl.css";
import { useEffect, useImperativeHandle, useRef, useState, type Ref } from "react";

import { API } from "@/lib/api";
import type { ScrapbookPlace } from "@/lib/types";

// Free and open: OpenFreeMap vector tiles (OSM buildings extruded to real heights) + Mapterhorn terrain.
const STYLE = "https://tiles.openfreemap.org/styles/liberty";
const TERRAIN = "https://tiles.mapterhorn.com/tilejson.json";
maplibregl.setWorkerUrl("/maplibre/maplibre-gl-worker.mjs");

export type ScrapbookMapHandle = { flyTo: (p: ScrapbookPlace) => Promise<void> };

type Props = {
  places: ScrapbookPlace[];
  selected: string | null;
  onSelect: (key: string) => void;
  pinMode: boolean; // the next map click pins a photo there
  onPin: (lat: number, lng: number) => void;
  handle: Ref<ScrapbookMapHandle>;
};

function photoMarker(place: ScrapbookPlace, onClick: () => void) {
  const el = document.createElement("button");
  el.type = "button";
  el.title = `${place.name}: ${place.photos.length} photo${place.photos.length > 1 ? "s" : ""}`;
  el.setAttribute("aria-label", el.title);
  el.className = "relative block h-12 w-12 overflow-hidden rounded-xl border-2 border-white bg-line shadow-lg transition hover:scale-110";
  const img = document.createElement("img");
  img.src = place.photos[0]?.thumb ?? "";
  img.alt = "";
  img.className = "h-full w-full object-cover";
  el.appendChild(img);
  if (place.photos.length > 1) {
    const badge = document.createElement("span");
    badge.textContent = String(place.photos.length);
    badge.className = "absolute -right-1 -top-1 rounded-full bg-harbor px-1.5 text-[10px] font-bold text-paper";
    el.appendChild(badge);
  }
  el.addEventListener("click", onClick);
  return el;
}

/** A 3D OpenStreetMap scene: extruded buildings, real terrain, openly licensed landmark models, photo pins. */
export default function ScrapbookMap({ places, selected, onSelect, pinMode, onPin, handle }: Props) {
  const box = useRef<HTMLDivElement>(null);
  const map = useRef<maplibregl.Map | null>(null);
  const markers = useRef<Map<string, HTMLElement>>(new Map());
  const three = useRef<{ manager: unknown; scene: { add: (o: unknown) => void; remove: (o: unknown) => void } } | null>(null);
  const models = useRef<Map<string, unknown>>(new Map());
  const [ready, setReady] = useState(false); // style loaded: pins and camera work
  const [ready3d, setReady3d] = useState(false); // terrain + three.js layer up: landmark models can be added
  const pinRef = useRef({ pinMode, onPin });
  useEffect(() => {
    pinRef.current = { pinMode, onPin };
  }, [pinMode, onPin]);

  useEffect(() => {
    if (!box.current) return;
    const loaded = models.current; // per map: a remount starts with an empty scene
    const m = new maplibregl.Map({
      container: box.current,
      style: STYLE,
      center: [0, 20],
      zoom: 1.5,
      pitch: 55,
      maxPitch: 80,
      canvasContextAttributes: { antialias: true },
    });
    m.addControl(new maplibregl.NavigationControl({ visualizePitch: true }), "top-right");
    // Not "load": that waits for every world-view background tile, and one stalled tile would hide the pins forever.
    m.once("style.load", async () => {
      setReady(true);
      m.addSource("terrain", { type: "raster-dem", url: TERRAIN, tileSize: 256 });
      m.setTerrain({ source: "terrain", exaggeration: 1 });
      m.setSky({ "sky-color": "#bfdbfe", "horizon-color": "#e0f2fe", "sky-horizon-blend": 0.6 });
      try {
        const { ThreeDManager } = await import("maplibre-gl-three");
        const manager = new ThreeDManager();
        await manager.init();
        const layer = manager.createLayer();
        m.addLayer(layer as unknown as maplibregl.CustomLayerInterface);
        const THREE = await import("three");
        const scene = layer.three.getScene();
        scene.add(new THREE.HemisphereLight(0xffffff, 0x8899aa, 2.2));
        const sun = new THREE.DirectionalLight(0xffffff, 1.6);
        sun.position.set(1, 2, 1);
        scene.add(sun);
        three.current = { manager, scene: scene as never };
      } catch (e) {
        console.warn("3D landmark models unavailable", e); // the map still works with extruded buildings
      }
      if (map.current === m) setReady3d(true);
    });
    m.on("click", (e) => {
      if (pinRef.current.pinMode) pinRef.current.onPin(e.lngLat.lat, e.lngLat.lng);
    });
    const observer = new ResizeObserver(() => m.resize());
    observer.observe(box.current);
    map.current = m;
    return () => {
      observer.disconnect();
      m.remove();
      map.current = null;
      three.current = null;
      loaded.clear();
      setReady(false);
      setReady3d(false);
    };
  }, []);

  // Photo pins + fit to all places.
  useEffect(() => {
    const m = map.current;
    if (!m || !ready) return;
    markers.current.forEach((el) => el.remove());
    markers.current.clear();
    const bounds = new maplibregl.LngLatBounds();
    for (const p of places) {
      const el = photoMarker(p, () => onSelect(p.key));
      new maplibregl.Marker({ element: el, anchor: "bottom" }).setLngLat([p.lng, p.lat]).addTo(m);
      markers.current.set(p.key, el);
      bounds.extend([p.lng, p.lat]);
    }
    if (!bounds.isEmpty()) m.fitBounds(bounds, { padding: 120, maxZoom: 16, pitch: 55, duration: 0 });
  }, [places, ready, onSelect]);

  // Landmark models: load each glTF once, place it on the ground at the model's coordinates.
  useEffect(() => {
    const m = map.current;
    const t = three.current;
    if (!m || !ready3d || !t) return;
    let cancelled = false;
    (async () => {
      const { GLTFLoader } = await import("three/examples/jsm/loaders/GLTFLoader.js");
      const loader = new GLTFLoader();
      const manager = t.manager as { getEcefMatrix: (p: { point: [number, number]; height: number }) => import("three").Matrix4 };
      for (const p of places) {
        if (!p.model || models.current.has(p.model.url)) continue;
        models.current.set(p.model.url, null);
        try {
          const gltf = await loader.loadAsync(`${API}${p.model.url}`);
          if (cancelled) return;
          const ground = m.queryTerrainElevation([p.model.lng, p.model.lat]) ?? 0;
          gltf.scene.applyMatrix4(manager.getEcefMatrix({ point: [p.model.lng, p.model.lat], height: ground }));
          t.scene.add(gltf.scene);
          models.current.set(p.model.url, gltf.scene);
          m.triggerRepaint();
        } catch (e) {
          console.warn("couldn't load landmark model", p.model.url, e);
        }
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [places, ready3d]);

  useEffect(() => {
    markers.current.forEach((el, key) => el.classList.toggle("ring-4", key === selected));
    markers.current.forEach((el, key) => el.classList.toggle("ring-harbor", key === selected));
  }, [selected, places]);

  useEffect(() => {
    if (box.current) box.current.style.cursor = pinMode ? "crosshair" : "";
  }, [pinMode]);

  useImperativeHandle(handle, () => ({
    flyTo: (p) =>
      new Promise<void>((resolve) => {
        const m = map.current;
        if (!m) return resolve();
        m.once("moveend", () => resolve());
        m.flyTo({ center: [p.lng, p.lat], zoom: 17, pitch: 65, bearing: (m.getBearing() + 70) % 360, duration: 3500, essential: true });
      }),
  }));

  return <div ref={box} className="h-full w-full" />;
}
