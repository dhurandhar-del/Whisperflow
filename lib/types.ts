/** Response shapes of the MediMantra v2 API (backend/src/medimantra). */

export const LANGUAGES = ["en", "hi", "te"] as const;
export type Language = (typeof LANGUAGES)[number];
export type TextSize = "normal" | "large" | "xlarge";
export type Role = "new" | "patient" | "family" | "clinician";
export type Scope = "doses" | "schedule" | "notes" | "vitals";
export type VoiceSpeed = "slow" | "normal";

export type Profile = {
  id: string;
  display_name: string;
  locale: Language;
  time_zone: string;
  text_size: TextSize;
  reduced_motion: boolean;
  simplified: boolean;
  reminders_enabled?: boolean;
  voice_speed: VoiceSpeed;
  birth_year: number | null;
};

export type SharedWithMe = {
  grant_id: string;
  scopes: Scope[];
  relationship: string;
  patient_id: string;
  display_name: string;
  locale: Language;
};

export type Me = {
  account: { id: string; email: string | null; display_name: string };
  role: Role;
  profile: Profile | null;
  shared_with_me: SharedWithMe[];
  provider: { id: string; display_name: string; specialty: string; verified: boolean; simulated: boolean } | null;
};

export type DoseStatus = "recorded" | "skipped" | "upcoming" | "due" | "overdue";

export type Occurrence = {
  id: string;
  medicine_name: string;
  dose_text: string;
  instructions: string;
  local_date: string;
  local_time: string;
  due_at: string;
  state: "pending" | "taken" | "skipped" | "canceled";
  status: DoseStatus;
  revision: number;
  can_confirm: boolean;
  state_at: string | null;
};

export type TodayCounts = Record<DoseStatus, number>;

export type Today = {
  patient: { id: string; display_name: string; locale: Language; time_zone: string };
  is_owner: boolean;
  local_date: string;
  refreshed_at: string;
  items: Occurrence[];
  counts: TodayCounts;
  next: Occurrence | null;
};

export type HistoryDay = { date: string } & TodayCounts;
export type DoseHistory = { days: HistoryDay[]; entries: Occurrence[] };

export type DraftItem = {
  medicine_name: string;
  dose_text: string;
  instructions: string;
  times: string[];
  start_date?: string | null;
  duration_days?: number | null;
  uncertain_fields?: string[];
};

export type DraftWarning = { kind: string; medicines?: string[]; ingredient?: string };

export type Draft = {
  id: string;
  source: "photo" | "manual";
  status: "processing" | "ready" | "failed" | "published" | "expired";
  revision: number;
  items: DraftItem[];
  warnings: DraftWarning[];
  error_code: string | null;
  created_at: string;
};

export type ScheduleItem = {
  id: string;
  medicine_name: string;
  dose_text: string;
  instructions: string;
  times: string[];
  start_date: string;
  end_date: string | null;
  provenance: string;
};

export type Schedule = {
  version: { id: string; version_no: number; valid_from: string } | null;
  items: ScheduleItem[];
};

export type Note = {
  id: string;
  observed_on: string;
  body: string;
  source: "typed" | "voice";
  revision: number;
  shared_with_family: boolean;
  created_at: string;
  updated_at: string;
  /** Owner only: who can see this note right now. */
  shared_with?: { kind: "family" | "clinician"; name: string }[];
  /** Key details extracted in the background (empty until then). */
  facts?: NoteFacts;
  /** Readings found in the note's text. */
  vitals?: { id: string; kind: VitalKind; value: number; value2: number | null; context: SugarContext | null }[];
};

export type NoteFacts = {
  symptoms?: { kind: string; body_part: string | null; severity: "mild" | "moderate" | "severe" | null; label: string | null }[];
  events?: { kind: string; label: string | null }[];
  medicines?: { name: string; action: string }[];
  vitals?: { kind: VitalKind; value: number; value2: number | null; context: SugarContext | null }[];
  by?: "rules" | "rules+model";
};

export type VitalKind = "bp" | "sugar" | "pulse" | "weight";
export type SugarContext = "fasting" | "after_food" | "random";
export type VitalSource = "voice" | "typed" | "note";

export type Vital = {
  id: string;
  kind: VitalKind;
  value: number;
  value2: number | null;
  context: SugarContext | null;
  measured_at: string;
  local_date: string;
  source: VitalSource;
  note_id: string | null;
  revision: number;
  created_at: string;
};

export type VitalPoint = Pick<Vital, "local_date" | "measured_at" | "value" | "value2" | "context" | "source">;
export type VitalTarget = { low: number; high: number; low2: number | null; high2: number | null; set_by: string };
export type VitalsList = { readings: Vital[]; targets: Partial<Record<VitalKind, VitalTarget>>; is_owner: boolean; range: { from: string; to: string } };

export type DayCounts = { date: string; taken: number; skipped: number; no_entry: number; due: number; upcoming: number };

export type HealthSummary = {
  patient: { id: string; display_name: string; time_zone: string; locale: Language };
  is_owner: boolean;
  range: { from: string; to: string };
  doses: { days: DayCounts[]; taken: number; due: number; pct: number | null; full_days: string[]; past_days: number } | null;
  notes: { count: number; recent: Note[] } | null;
  vitals: {
    latest: Partial<Record<VitalKind, Vital>>;
    series: Record<VitalKind, VitalPoint[]>;
    targets: Partial<Record<VitalKind, VitalTarget>>;
  } | null;
};

export type ClinicianVisit = {
  id: string;
  status: VisitStatus;
  starts_at: string;
  ends_at: string;
  patient_name: string;
  patient_age: number | null;
  patient_time_zone: string;
  records_shared: number;
  packet_ready: boolean;
};

export type GuideSource = { guide_id: string; title: string; body: string; app_path: string | null; version_no: number };

export type DoseProposal = {
  id: string;
  action: "dose_taken" | "dose_skipped";
  expires_at: string;
  summary: { name: string; dose: string; time: string; occurrence_id: string; dose_action: "taken" | "skipped" };
};

export type NoteProposal = {
  id: string;
  action: "save_note";
  expires_at: string;
  summary: {
    observed_on: string;
    body: string;
    date_how: string;
    date_label: string;
    readings?: { kind: VitalKind; value: number; value2: number | null; context: SugarContext | null }[];
  };
};

export type VitalReading = { kind: VitalKind; value: number; value2: number | null; context: SugarContext | null; unit: string; label: string };

export type VitalProposal = {
  id: string;
  action: "save_vital";
  expires_at: string;
  summary: { readings: VitalReading[]; label: string; measured_at: string; time: string };
};

export type RelayStatusKind = "on_the_way" | "getting_ready" | "will_call" | "cannot_come" | "other";
export type RelayState = "queued" | "calling" | "answered" | "responded" | "no_answer" | "failed" | "unknown";
export type Relay = {
  id: string;
  state: RelayState;
  issue: string;
  response_text: string | null;
  response_status: RelayStatusKind | null;
  response_at: string | null;
  simulated: boolean;
  created_at: string;
  updated_at: string;
  contact: { id: string; name: string };
};

export type CallProposal = {
  id: string;
  action: "call_contact";
  expires_at: string;
  summary: { contact_id: string; contact_name: string; issue: string };
};

export type VoiceChoice = {
  occurrence_id: string;
  dose_action: "taken" | "skipped";
  name: string;
  dose: string;
  time: string;
};

export type VoiceTurn = {
  turn_id: string;
  transcript: string | null;
  locale: Language;
  decided_by: string;
  speech_url: string;
  intent: string;
  display_text: string;
  proposal?: DoseProposal | NoteProposal | VitalProposal | CallProposal;
  contact_choices?: { id: string; name: string }[];
  issue?: string;
  choices?: VoiceChoice[];
  notes?: Note[];
  sources?: GuideSource[];
  navigate?: string | null;
  items?: Occurrence[];
};

export type ConfirmResult =
  | {
      result: "dose_recorded";
      occurrence: Occurrence;
      event_id: string;
      undo: { occurrence_id: string; expected_revision: number };
      display_text: string;
      speech_url: string;
    }
  | { result: "note_saved"; note: Note; display_text: string; speech_url: string }
  | { result: "vital_saved"; readings: Vital[]; display_text: string; speech_url: string }
  | { result: "call_started"; relay: Relay; display_text: string; speech_url: string };

export type Grant = { id: string; scopes: Scope[]; relationship: string; created_at: string; grantee: string };
export type PendingInvite = {
  id: string;
  intended_email: string;
  relationship: string;
  scopes: Scope[];
  expires_at: string;
  created_at: string;
};
export type Sharing = { grants: Grant[]; pending_invites: PendingInvite[] };

export type Slot = {
  id: string;
  starts_at: string;
  ends_at: string;
  provider_id: string;
  display_name: string;
  specialty: string;
  simulated: boolean;
};

export type VisitStatus = "requested" | "confirmed" | "canceled" | "failed" | "declined";

export type Doctor = {
  id: string;
  display_name: string;
  specialty: string;
  simulated: boolean;
  open_slots: number;
  next_open: string | null;
};

/** One slot on the doctor's own calendar: free, or with the request/booking on it. */
export type CalendarSlot = {
  slot_id: string;
  starts_at: string;
  ends_at: string;
  appointment_id: string | null;
  status: "requested" | "confirmed" | null;
  requested_at: string | null;
  patient_name: string | null;
  patient_age: number | null;
  patient_time_zone: string | null;
  patient_note: string | null;
  records_shared: number;
  packet_ready: boolean;
};

export type Visit = {
  id: string;
  status: VisitStatus;
  created_at: string;
  updated_at: string;
  starts_at: string;
  ends_at: string;
  display_name: string;
  specialty: string;
  simulated: boolean;
  provider_id: string;
  patient_note: string | null;
  doctor_note: string | null;
  decided_at: string | null;
  packet_id: string | null;
  packet_revoked_at: string | null;
};

export type PacketRecords = {
  patient: { display_name: string; time_zone: string; locale: Language; age?: number | null } | null;
  notes: { id: string; observed_on: string; body: string; revision: number; source: string }[];
  schedule: {
    id: string;
    medicine_name: string;
    dose_text: string;
    instructions: string;
    times: string[];
    provenance: string;
    version_no: number;
    valid_from: string;
  }[];
  dose_summary: {
    from: string;
    to: string;
    recorded: number;
    skipped: number;
    no_entry: number;
    note: string;
  } | null;
  dose_days?: DayCounts[];
  vitals?: Pick<Vital, "id" | "kind" | "value" | "value2" | "context" | "local_date" | "source">[];
};

export type Preview = { preview: PacketRecords; preview_hash: string };

export type Packet = {
  appointment: { id: string; status: VisitStatus; starts_at: string; ends_at: string };
  patient: PacketRecords["patient"];
  consent_at: string | null;
  expires_at: string;
  records: PacketRecords;
};

export type HelpContact = { id: string; name: string; phone: string; auto_contact: boolean; verified: boolean };
export type HelpState = "scheduled" | "canceled" | "dispatching" | "connected" | "failed" | "unknown";
export type HelpAttempt = {
  id: string;
  state: HelpState;
  cancel_deadline: string;
  simulated: boolean;
  created_at: string;
  updated_at: string;
  recipient?: { name: string; phone: string };
};
