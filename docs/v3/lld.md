# Low-level design (v3)

## 1. Backend class diagram

The backend is functional Python (FastAPI routers, plain functions over a psycopg cursor). The diagram groups each module's public surface as a class so the dependencies are visible. ★ marks what v3 adds.

```mermaid
classDiagram
    direction LR

    class Actor {
        +UUID account_id
        +str kind
        +str email
        +str display_name
    }
    class RequestKey {
        +existing: dict|None
        +store(result) dict
    }
    class common {
        +own_profile(cur, actor) dict
        +readable_profile(cur, actor, patient_id) (dict, bool)
        +scopes_for(cur, actor, patient_id) set
    }

    class VitalsRoutes {
        ★
        +GET /v2/vitals(patient_id?, kind?, from?, to?)
        +POST /v2/vitals(VitalIn) idempotent
        +DELETE /v2/vitals/{id}(expected_revision)
    }
    class VitalsStore {
        ★
        +insert_reading(cur, patient, Reading, source, note_id?) dict
        +list_readings(cur, patient_id, kind?, frm, to) list
        +latest_by_kind(cur, patient_id) dict
        +targets(cur, patient_id) dict
        +sync_note_readings(cur, patient, note) list
        +drop_note_readings(cur, note_id)
    }
    class VitalsParser {
        ★
        +parse_readings(text) list~Reading~
        -BP_RX, SUGAR_RX, PULSE_RX, WEIGHT_RX
        -plausible(Reading) bool
    }
    class Reading {
        ★
        +kind: bp|sugar|pulse|weight
        +value: float
        +value2: float|None
        +context: fasting|after_food|random|None
        +unit: str
    }

    class HealthRoutes {
        ★
        +GET /v2/health/summary(patient_id?, days=7)
    }
    class HealthSummary {
        ★
        +dose_days(cur, p, frm, to) list~DayCounts~
        +adherence(days) Adherence
        +notes_section(cur, p, frm) dict
        +vitals_section(cur, p, frm) dict
    }

    class NotesRoutes {
        +GET /v2/notes  (+shared_with, +vitals ★)
        +POST /v2/notes (+auto vitals ★)
        +PATCH /v2/notes/{id} (+resync ★)
        +DELETE /v2/notes/{id} (+drop vitals ★)
    }
    class VoiceService {
        +decide(text, locale, medicines)
        +resolve_dose(...)
        +propose_note(...)
        +propose_vital(...) ★
    }
    class VoiceRouter {
        +rule_decision(text, medicines) dict|None
        VITAL_RX ★
    }
    class VoiceRoutes {
        +POST /v2/voice/turns
        +POST /v2/voice/proposals/{id}/confirm (+save_vital ★)
        +GET /v2/voice/turns/{id}/speech (+voice_speed ★)
    }
    class VisitsRoutes {
        +build_preview(..., include_vitals ★)
        +POST /v2/visits/preview
        +POST /v2/visits
        +GET /v2/visits/{id}/packet
        +GET /v2/clinician/visits (via mm.clinician_visits ★)
    }
    class IdentityRoutes {
        +GET /v2/me (+voice_speed, birth_year ★)
        +PATCH /v2/me/preferences (+voice_speed ★)
    }
    class Emulator {
        +POST /dev-idp/token
        +POST /dev-idp/phone/start ★
        +POST /dev-idp/phone/verify ★
    }
    class ModelProvider {
        <<interface>>
        +transcribe(audio, mime, locale, hint) str
        +decide(text, locale, medicines) dict
        +speak(text, locale, speed ★) Iterator~bytes~
    }

    VitalsRoutes --> VitalsStore
    VitalsRoutes --> RequestKey
    VitalsRoutes --> common
    VitalsStore --> VitalsParser
    VitalsParser --> Reading
    HealthRoutes --> HealthSummary
    HealthSummary --> VitalsStore
    HealthRoutes --> common
    NotesRoutes --> VitalsStore
    VoiceRoutes --> VoiceService
    VoiceService --> VoiceRouter
    VoiceService --> VitalsParser
    VoiceRoutes --> VitalsStore
    VoiceRoutes --> ModelProvider
    VisitsRoutes --> VitalsStore
    VisitsRoutes --> HealthSummary
    VitalsRoutes ..> Actor
    HealthRoutes ..> Actor
```

## 2. Frontend class diagram

```mermaid
classDiagram
    direction TB

    class RootLayout {
        <<server>>
        +getMe() Me
        +getDisplay() Display
        renders Header, Orbs, PillNav
    }
    class Header {
        <<server>>
        +role: Role
        +name: string
    }
    class PillNav {
        <<client>>
        +role: Role
        tabs: Home, Today, TapToSpeak, Health, Notes
    }
    class ui {
        <<module>>
        +Glass(props)
        +Chip(tone, icon, children)
        +btn.primary / secondary / help / quiet
        +PageTitle(title, subtitle)
        +StatTile(icon, value, label, hint)
        +Notice(kind)
        +LiveRegion(message)
    }
    class charts {
        <<module>>
        +AdherenceRing(pct)
        +StackedDays(days, legend, table)
        +Sparkline(points, band?)
        +BpChart(readings, band)
        +ReadingsTable(readings)
    }
    class api {
        <<module>>
        +api~T~(path, opts) Promise~T~
        +ApiError(status, code, retryable)
    }
    class apiServer {
        <<module>>
        +apiGet~T~(path)
        +apiGetOrNull~T~(path)
        +requireRole(roles)
    }
    class i18n {
        <<module>>
        +getDictionary(lang) Dictionary
        +errorText(t, code)
    }

    class HomePage { <<server>> }
    class HealthPage { <<server>> ★ }
    class VitalsPage { <<server>> ★ }
    class VitalsClient { <<client>> ★ +add reading form, delete }
    class TodayClient { <<client>> }
    class VoiceClient { <<client>> +listening, confirm, vital proposal ★ }
    class NotesClient { <<client>> +shared_with chips ★ }
    class DoctorClient { <<client>> +vitals checkbox ★ }
    class SettingsClient { <<client>> +voice speed ★, help contact ★ }
    class SignInForm { <<client>> +phone → code ★, say number ★, demo roles }
    class PersonPage { <<server>> +health this week ★ }
    class ClinicianVisitPage { <<server>> +patient dashboard ★ }

    RootLayout --> Header
    RootLayout --> PillNav
    HomePage --> ui
    HomePage --> apiServer
    HealthPage --> charts
    HealthPage --> apiServer
    VitalsPage --> VitalsClient
    VitalsClient --> charts
    VitalsClient --> api
    TodayClient --> api
    VoiceClient --> api
    NotesClient --> api
    DoctorClient --> api
    SettingsClient --> api
    SignInForm --> api
    PersonPage --> charts
    ClinicianVisitPage --> charts
    ui --> i18n
```

Rule kept from v2: pages are server components that fetch with the session cookie. Interactive parts are client islands that call `/v2/*` on the same origin.

## 3. Data model additions

Migration `004_vitals.sql` runs once and adds the tables and columns. `005_vitals_policies.sql` re-runs on every migrate, like `002_policies.sql`, because `002` drops and recreates every policy.

```mermaid
erDiagram
    PATIENT_PROFILE ||--o{ VITAL_READING : records
    PATIENT_PROFILE ||--o{ VITAL_TARGET : has
    HEALTH_NOTE |o--o{ VITAL_READING : "found in"
    PATIENT_PROFILE ||--o{ GRANT : authorizes
    VISIT_PACKET ||--o{ PACKET_ITEM : includes

    PATIENT_PROFILE {
        uuid id
        text voice_speed "★ slow | normal"
        int birth_year "★ nullable"
    }
    VITAL_READING {
        uuid id
        uuid patient_id
        text kind "bp | sugar | pulse | weight"
        numeric value "systolic, mg/dL, bpm, kg"
        numeric value2 "diastolic (bp only)"
        text context "fasting | after_food | random (sugar)"
        timestamptz measured_at
        date local_date
        text source "voice | typed | note"
        uuid note_id "nullable"
        uuid created_by
        int revision
        timestamptz deleted_at
    }
    VITAL_TARGET {
        uuid patient_id
        text kind
        numeric low
        numeric high
        numeric low2
        numeric high2
        text set_by "e.g. Dr. Meera Rao"
    }
    GRANT {
        text[] scopes "★ adds vitals"
    }
    PACKET_ITEM {
        text kind "★ adds vital"
    }
```

Constraints and indexes:

- `vital_readings`: check `kind`, `source`, and `context`, which is allowed only for sugar. `value2` is required exactly when `kind = 'bp'`, and the plausible-range checks are repeated in SQL as the final guard. Index `(patient_id, local_date desc) where deleted_at is null` and `(note_id) where note_id is not null`.
- `vital_targets`: primary key `(patient_id, kind)`.
- `voice_proposals.action` gains `save_vital`. `grants.scopes` and `invite_tokens.scopes` gain `vitals`. `packet_items.kind` gains `vital` (one row per shared reading).

RLS (`005_vitals_policies.sql`):

| Table | mm_api policy |
| --- | --- |
| `vital_readings` | owner: all (`mm.owns(patient_id)`). Family: select where `deleted_at is null and mm.has_scope(patient_id, 'vitals')` |
| `vital_targets` | owner: select. Family: select with `vitals` scope. Rows are seeded by the owner role (clinician-set targets are outside v3 scope) |

`mm.clinician_visits()` is a `SECURITY DEFINER` function that returns, for the provider linked to `mm.actor()` only, upcoming `requested` and `confirmed` appointments: id, status, times, patient display name, age from `birth_year`, a count of shared records from the packet snapshot, and whether the packet is readable. It returns no health content.

## 4. API contracts (new and changed)

### `GET /v2/health/summary?patient_id=&days=7`

```json
{
  "patient": {"id": "…", "display_name": "Kamala Devi", "time_zone": "Asia/Kolkata"},
  "is_owner": true,
  "range": {"from": "2026-11-23", "to": "2026-11-29"},
  "doses": {
    "days": [{"date": "2026-11-23", "taken": 2, "skipped": 3, "no_entry": 0, "upcoming": 0, "due": 0}],
    "taken": 27, "due": 33, "pct": 82,
    "full_days": ["2026-11-25", "2026-11-26", "2026-11-28"], "past_days": 6
  },
  "notes": {"count": 3, "recent": [{"id": "…", "observed_on": "2026-11-27", "body": "…", "shared_with": []}]},
  "vitals": {
    "latest": {"bp": {"value": 128, "value2": 82, "measured_at": "…", "source": "voice"}},
    "series": {"bp": [{"local_date": "…", "value": 128, "value2": 82}]},
    "targets": {"bp": {"low": 90, "high": 140, "low2": 60, "high2": 90, "set_by": "Dr. Meera Rao"}}
  }
}
```

`due` counts doses whose time has passed: taken, skipped, or no entry. Upcoming doses are not in the denominator. Any section the caller may not read is `null`. Family needs `doses`, `notes` or `vitals` respectively. A caller with no access gets 404.

### `GET /v2/vitals?patient_id=&kind=&from=&to=`

Returns `{"readings": [...], "targets": {...}, "is_owner": bool}`, newest first. The range is at most 92 days and defaults to the last 30.

### `POST /v2/vitals` (owner, `Idempotency-Key` required)

```json
{"kind": "bp", "value": 130, "value2": 82, "context": null, "measured_at": "2026-11-29T08:00:00+05:30", "source": "typed"}
```

`measured_at` defaults to now, cannot be in the future, and cannot be more than 30 days old. Out-of-range values return `422 vital_out_of_range` with `detail.kind`.

### `DELETE /v2/vitals/{id}?expected_revision=` (owner)

Soft delete. A reading that came from a note is removed by editing or deleting the note.

### Notes (changed)

Each note gains `shared_with: [{"kind": "family"|"clinician", "name": "Ravi Kumar"}]` and `vitals: [{"id", "kind", "value", "value2"}]` (readings found in it). Creating or editing a note re-runs `parse_readings` on its text. Deleting it soft-deletes the linked readings.

### Voice (changed)

A turn can return `intent: "log_vital"` with `proposal: {"action": "save_vital", "summary": {"readings": [Reading…], "label": "BP 130/82"}}`. Confirming it returns `{"result": "vital_saved", "readings": [...]}`.

### Visits (changed)

Preview and booking accept `include_vitals: bool` (default true). The snapshot gains `vitals: [{kind, value, value2, context, local_date, source}]` (last 14 days) and `dose_days: [...]` (last 7 days, same shape as the summary). `GET /v2/clinician/visits` returns `requested` and `confirmed` visits with `patient_age`, `records_shared` and `packet_ready`.

### Identity (changed)

`profile` gains `voice_speed` and `birth_year`. `PATCH /v2/me/preferences` accepts `voice_speed`.

Emulator only (`MM_IDP_EMULATOR=true`, never in production):

| Endpoint | Body | Result |
| --- | --- | --- |
| `POST /dev-idp/phone/start` | `{"phone": "+91 98765 43210"}` | `{"sent": true, "demo_code": "482913", "expires_in": 300}`. The code is stored in Redis for 5 minutes. Rate limited per phone. |
| `POST /dev-idp/phone/verify` | `{"phone", "code"}` | `{"id_token"}` for the account mapped to that number. Demo numbers map to the seeded accounts. Any other number gets a fresh emulator identity. After 5 wrong codes the code is burned. |

## 5. Reading parser

`vitals/parse.py`. The parser is deterministic and the same code runs for voice, typed notes and voice notes. It never calls the model.

| Kind | Triggers (en, Hinglish, hi, te) | Value pattern | Plausible range |
| --- | --- | --- | --- |
| `bp` | bp, blood pressure, pressure, बीपी, ब्लड प्रेशर, రక్తపోటు, బీపీ | `130/82`, `130 over 82`, `130 by 82`, `130 पर 82` | sys 60–260, dia 30–160, sys > dia |
| `sugar` | sugar, glucose, शुगर, शक्कर, షుగర్ | number, optional `mg/dl` | 20–600 |
| `pulse` | pulse, heart rate, नब्ज़, पल्स, నాడి, పల్స్ | number, optional `bpm` | 25–220 |
| `weight` | weight, वज़न, वजन, బరువు | number, optional `kg` | 10–300 |

Sugar context is `fasting` for words such as fasting, empty stomach, खाली पेट, ఖాళీ కడుపు. It is `after_food` for after food, after meal, PP, खाने के बाद, తిన్న తర్వాత. Otherwise it is `random`. A sentence can yield several readings ("BP 128/82, pulse 76"). Implausible values are dropped. They are never clamped.

## 6. State machines

### Voice vital proposal

```mermaid
stateDiagram-v2
    [*] --> Parsed: transcript has a plausible reading
    [*] --> Unclear: keyword but no plausible value
    Parsed --> Proposed: proposal stored (2 min TTL)
    Proposed --> Saved: confirm (same actor, unexpired, unused)
    Proposed --> Expired: TTL passes
    Proposed --> Discarded: "No, change"
    Saved --> [*]
    Unclear --> [*]: reply asks to say e.g. "BP 130 over 82"
```

### Phone sign-in (emulator)

```mermaid
stateDiagram-v2
    [*] --> EnterNumber
    EnterNumber --> CodeSent: start (valid +91 number)
    EnterNumber --> EnterNumber: invalid number
    CodeSent --> SignedIn: verify (code matches, < 5 min)
    CodeSent --> CodeSent: wrong code (attempts < 5)
    CodeSent --> EnterNumber: expired or 5 wrong codes
    SignedIn --> [*]: POST /v2/session → hard navigate
```

## 7. Error codes added

| Code | HTTP | Meaning |
| --- | --- | --- |
| `vital_out_of_range` | 422 | The value is outside the plausible range for the kind |
| `measured_in_future` | 422 | `measured_at` is later than now |
| `measured_too_old` | 422 | More than 30 days ago |
| `stale_revision` | 409 | (reused) The reading changed since it was read |
| `otp_invalid` | 401 | Wrong code |
| `otp_expired` | 410 | No live code for this number |
| `otp_rate_limited` | 429 | Too many codes requested |

Each code gets localized text in `lib/i18n.ts` for English, Hindi and Telugu.
