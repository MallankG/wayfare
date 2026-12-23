import {
  Beer, Binoculars, Bus, CarTaxiFront, Castle, Church, Coffee, Fish, Flower2, Footprints, Landmark, MapPin, Martini, Palette, PawPrint, Plane,
  Ship, ShoppingBasket, TrainFront, TramFront, Trees, Utensils, type LucideIcon,
} from "lucide-react";

import type { LegMode } from "@/lib/types";

const MODES: Record<LegMode, LucideIcon> = {
  walk: Footprints, transit: TramFront, taxi: CarTaxiFront, train: TrainFront, bus: Bus, flight: Plane, ferry: Ship,
};
const PLACES: Record<string, LucideIcon> = {
  museum: Landmark, gallery: Palette, viewpoint: Binoculars, park: Trees, garden: Flower2, castle: Castle, palace: Castle, landmark: Church,
  market: ShoppingBasket, zoo: PawPrint, aquarium: Fish, cafe: Coffee, bar: Martini, pub: Beer,
};

export function ModeIcon({ mode, className = "size-4" }: { mode: LegMode; className?: string }) {
  const Icon = MODES[mode];
  return <Icon aria-hidden className={`inline-block shrink-0 ${className}`} />;
}

export function PlaceIcon({ category, kind, className = "size-4" }: { category: string; kind: string; className?: string }) {
  const Icon = kind === "meal" ? Utensils : (PLACES[category] ?? MapPin);
  return <Icon aria-hidden className={`inline-block shrink-0 ${className}`} />;
}
