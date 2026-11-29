/** Response shapes of the MediMantra v2 API (backend/src/medimantra). */

export const LANGUAGES = ["en", "hi", "te"] as const;
export type Language = (typeof LANGUAGES)[number];
export type TextSize = "normal" | "large" | "xlarge";
export type Role = "new" | "patient" | "family" | "clinician";
export type Scope = "doses" | "schedule" | "notes";

export type Profile = {
  id: string;
  display_name: string;
  locale: Language;
  time_zone: string;
  text_size: TextSize;
  reduced_motion: boolean;
  simplified: boolean;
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
  summary: { observed_on: string; body: string; date_how: string; date_label: string };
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
  proposal?: DoseProposal | NoteProposal;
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
  | { result: "note_saved"; note: Note; display_text: string; speech_url: string };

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

export type VisitStatus = "requested" | "confirmed" | "canceled" | "failed";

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
  packet_id: string | null;
  packet_revoked_at: string | null;
};

export type PacketRecords = {
  patient: { display_name: string; time_zone: string; locale: Language } | null;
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
