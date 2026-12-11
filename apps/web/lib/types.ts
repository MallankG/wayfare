// Mirrors services/agents/agents/schemas.py (JSON mode). Times are "HH:MM:SS", datetimes ISO without zone (trip-local).

export type PlaceRef = {
  place_id: string;
  name: string;
  category: string;
  lat: number;
  lng: number;
  city: string;
  wikidata?: string | null;
  popularity: number;
  opening_hours?: string | null;
  website?: string | null;
  photo_url?: string | null;
  tags: Record<string, string>;
};

export type LegStep = {
  mode: string;
  line?: string | null;
  color?: string | null;
  from_name: string;
  to_name: string;
  depart?: string | null;
  duration_min: number;
};

export type LegMode = "walk" | "transit" | "taxi" | "train" | "bus" | "flight" | "ferry";

export type Leg = {
  mode: LegMode;
  from_name: string;
  to_name: string;
  depart: string;
  arrive: string;
  distance_m?: number | null;
  cost?: number | null;
  cost_is_estimate: boolean;
  polyline?: string | null;
  steps: LegStep[];
  provider?: string | null;
  deep_link?: string | null;
  why: string;
};

export type Slot = {
  id: string;
  start: string;
  end: string;
  kind: "activity" | "meal" | "lodging" | "free";
  place?: PlaceRef | null;
  cost?: number | null;
  cost_is_estimate: boolean;
  source: "must_visit" | "suggested" | "user_edit" | "system";
  description: string;
  tips: string[];
  booking?: string | null;
  leg_in?: Leg | null;
  locked: boolean;
  pinned_start?: string | null;
  notes?: string | null;
  warnings: string[];
};

export type Weather = { summary: string; t_max?: number | null; t_min?: number | null; rain_prob?: number | null };

export type Day = {
  date: string;
  city: string;
  theme: string;
  slots: Slot[];
  leg_home?: Leg | null;
  unscheduled: string[];
  weather?: Weather | null;
  subtotal: number;
};

export type Stay = {
  city: string;
  name: string;
  lat: number;
  lng: number;
  check_in: string;
  check_out: string;
  nightly: number;
  rooms: number;
  stars?: number | null;
  rating?: number | null;
  cost_is_estimate: boolean;
  provider?: string | null;
  deep_link?: string | null;
  photo_url?: string | null;
};

export type Brief = {
  label: string;
  destinations: string[];
  origin?: string | null;
  start: string;
  end: string;
  travellers: number;
  currency: string;
  budget_pp?: number | null;
  comfort: "budget" | "mid" | "luxury";
  pace: "relaxed" | "balanced" | "packed";
  interests: string[];
  dietary: string[];
  must_visit: string[];
};

export type Issue = {
  code: string;
  severity: "error" | "warning";
  message: string;
  owner: string;
  day_index?: number | null;
  slot_id?: string | null;
};

export type Itinerary = {
  brief: Brief;
  legs: Leg[];
  stays: Stay[];
  days: Day[];
  total_pp: number;
  cost_breakdown: Record<string, number>;
  validation: { issues: Issue[] };
  attributions: string[];
};

export type ItineraryEnvelope = { id: string; version: number; data: Itinerary };

export type ChatMessage = {
  id?: number;
  role: "user" | "assistant";
  author?: string;
  member_id?: string | null;
  text: string;
  quick_replies?: string[];
  itinerary_id?: string;
  variants?: string[];
  error?: boolean;
};

export type Member = { id: string; name: string; role: "organiser" | "member"; channel: string };

export type Variant = {
  id: string;
  label: string;
  total_pp: number;
  currency: string;
  budget_pp?: number | null;
  days: number;
  pace: string;
  comfort: string;
  highlights: string[];
  cost_breakdown: Record<string, number>;
  errors: number;
  votes: string[];
};

export type TripView = {
  trip: { id: string; title: string; code: string | null; locked: boolean; channel: string };
  mode: "edit" | "view";
  me: Member | null;
  members: Member[];
  messages: ChatMessage[];
  active_run: string | null;
  itinerary: (ItineraryEnvelope & { label?: string }) | null;
  variants: Variant[];
  notes: { text: string; version: number };
};

export type LiveEvent =
  | { type: "message"; id: number; role: "user" | "assistant"; author: string; text: string }
  | { type: "progress"; step: string; run_id?: string }
  | { type: "done" | "error"; run_id?: string }
  | { type: "itinerary" | "variants" | "votes" | "member" | "photos" }
  | { type: "notes"; text: string; version: number; by: string }
  | { type: "presence"; members: { id: string; name: string }[] }
  | { type: "typing"; member_id: string; name: string }
  | { type: "member_removed"; member_id: string }
  | { type: "room"; locked: boolean };

export type PatchOp =
  | { type: "move_slot"; slot_id: string; to_day: number; to_index: number }
  | {
      type: "update_slot";
      slot_id: string;
      duration_min?: number;
      pinned_start?: string;
      clear_pin?: boolean;
      notes?: string;
    }
  | { type: "remove_slot"; slot_id: string }
  | { type: "add_slot"; day: number; index: number; place: PlaceRef; kind: "activity" | "meal"; duration_min: number }
  | { type: "lock_slot"; slot_id: string; locked: boolean };

export type RunEvent =
  | { type: "progress"; step: string }
  | { type: "message"; role: "assistant"; text: string; quick_replies?: string[] }
  | { type: "itinerary"; itinerary_id: string; version: number }
  | { type: "done" }
  | { type: "error"; text: string };

export type PhotoCard = {
  id: string;
  by: string;
  mine: boolean;
  caption: string;
  taken_at: string | null;
  status: "processing" | "ready" | "failed";
  error?: string | null;
  thumb: string | null;
  url: string | null;
};

export type ScrapbookPlace = {
  key: string;
  place_id: string | null;
  name: string;
  lat: number;
  lng: number;
  photos: PhotoCard[];
  model: { url: string; lat: number; lng: number; title: string; attribution: string } | null;
};

export type Scrapbook = { places: ScrapbookPlace[]; unplaced: PhotoCard[]; pending: PhotoCard[] };

export type TemplateCard = {
  slug: string;
  title: string;
  summary: string;
  tags: string[];
  destinations: string[];
  days: number;
  total_pp: number;
  currency: string;
  comfort: string;
  pace: string;
  cover_url: string | null;
  uses: number;
};

export type TemplateDetail = TemplateCard & { itinerary: Itinerary };

/** A dashboard card from POST /me/trips: one per trip this browser holds a key for. */
export type MyTrip = {
  trip_id: string;
  title: string;
  room: boolean;
  code: string | null;
  locked: boolean;
  you: Member;
  members: number;
  voting: boolean;
  destinations: string[];
  start: string | null;
  end: string | null;
  currency: string | null;
  total_pp: number | null;
  last_active: string;
};
