# Plan (v3 revamp)

Status, 29 November 2026: phases 1 to 5 are implemented. See [Verification results](#verification-results) at the end.

## Decisions

| Question | Decision | Why |
| --- | --- | --- |
| Rebuild or restyle? | Restyle in place. Keep every v2 route, API and safety rule, swap the design system, rebuild page layouts to match the design, and add two screens. | v2 already implements the transaction, consent and failure behaviour the design depends on. |
| Where do Health and Vitals live? | `/health` and `/health/vitals`, a new `vitals` module, and a `health` read model | The design links Vitals from Health. Readings are a separate record type, not notes. |
| Who can see vitals? | New `vitals` grant scope for family, and a new packet item for clinicians | Same consent model as notes and doses, with no new bypass. |
| Notes that contain a reading | Auto-create a linked reading (`source = note`) and show *Added to vitals* | Matches the design's "From a note" rows. The patient wrote the text, and deleting or editing the note keeps them in sync. |
| "Range Dr. Rao set for you" | `vital_targets` rows, seeded for the demo. If no target exists, no band is drawn and no claim is made. | Clinician target editing is out of scope. The UI shows a band only when a row exists. |
| Phone sign-in | Emulator-only OTP. Demo numbers map to the seeded accounts. One-tap demo roles remain for judges. | No SMS vendor exists yet. Production uses the managed identity provider (v2 stage 4). |
| Clinician list shows *Requested* | `mm.clinician_visits()` definer function. Packet contents still require *Confirmed*. | The design lists requested visits, and the packet rules stay strict. |
| Video call | "Join call" activates 10 minutes before the start and opens the provider link when one exists. Otherwise it shows when the doctor will call. | No live video vendor exists. The screen never pretends a call is connected. |
| Dark mode | Keep it, with a plum-on-night palette using the same token names | v2 supports it and older users often invert their displays. |

## Work breakdown

### Phase 1: Backend

- [x] `migrations/004_vitals.sql`: `vital_readings`, `vital_targets`, profile `voice_speed` and `birth_year`, widen scope, action and packet-kind checks
- [x] `migrations/005_vitals_policies.sql`: RLS, grants, `mm.clinician_visits()`
- [x] `vitals/parse.py`: multilingual reading parser with plausible ranges
- [x] `vitals/store.py` and `vitals/routes.py`: list, create (idempotent), delete, note sync
- [x] `health/routes.py`: `GET /v2/health/summary`
- [x] `memory/routes.py`: `shared_with`, linked `vitals`, sync on create, edit and delete
- [x] `voice`: `log_vital` rule and intent, `save_vital` proposal and confirm, localized replies, TTS speed from `voice_speed`
- [x] `access`: accept `vitals` scope
- [x] `visits`: `include_vitals`, `dose_days` in the snapshot, clinician list via the function
- [x] `identity`: `voice_speed` and `birth_year` in `/me` and preferences. Emulator phone start and verify.
- [x] Tests: parser, vitals CRUD and RLS (family with and without scope), summary maths, voice vital confirm, note sync, clinician list, OTP

### Phase 2: Design system

- [x] Tokens in `globals.css` (light and dark), fonts through `next/font` (Atkinson Hyperlegible, Sora)
- [x] `components/ui.tsx`: `Glass`, `Chip`, `btn.*`, `PageTitle`, `StatTile`, and `Notice` restyled
- [x] Shell: `Header` (logo, name, settings, sign out), ambient orbs, `PillNav` (desktop floating, phone full-width)
- [x] `components/charts.tsx`: adherence ring, stacked days and table, sparkline, BP chart with band

### Phase 3: Screens (design order)

| # | Design | Route | Work |
| --- | --- | --- | --- |
| 0 | Sign in | `/signin` | Two-column hero and glass card. Phone, then code. Say your number. Family and clinician demo links. |
| 1 | Home | `/` | Next-medicine hero with *I took it*, help card, Ask MediMantra with examples, 4 tiles (Today, Doctor visit, My health, Family) |
| 2–3 | Listening, Confirm | `/voice` | Big waveform orb, bubbles, *Shall I record this?*, *Yes, record it* and *No, change*, vital proposals |
| 4 | Today | `/today` | Count chips. Rows with time, name and instructions, plus a status chip or *I took it*. Add prescription link. |
| 5 | Add prescription | `/today/setup` | Photo panel and review grid (name, code, plain words, Looks right) |
| 6 | Health dashboard | `/health` | New |
| 7 | Vitals | `/health/vitals` | New |
| 8 | Notes | `/notes` | Say or type buttons, 2-column cards with date chip, Edit, and share chips |
| 9 | Doctor visit | `/doctor` | Visit card plus "What the doctor will see" checklist |
| 10 | Family sharing | `/family` | People rows with avatar, relationship, *Can see*, Change, and Invite |
| 11 | Get help | `/help` | Countdown disc, Cancel and Call now, Call 112 |
| 12 | Settings | `/settings` | Segmented controls, toggle, help contact |
| 13 | Family people | `/` (family) | Person card with chips |
| 14 | Family person | `/people/[id]` | Today, 7-day chips, shared note, health this week |
| 15 | Clinician visits | `/clinician` | Day-grouped rows with age, records and status |
| 16 | Visit prep | `/clinician/visits/[id]` | Shared records with provenance chips, visit card, patient dashboard |

Every new string gets English, Hindi and Telugu text in `lib/i18n.ts`.

### Phase 4: Backfilled demo data (`python -m medimantra.demo --reset`)

| Who | Data |
| --- | --- |
| Kamala Devi, 68 (`kamala.demo@example.com`, +91 98765 43210) | Amlodipine 5 mg 8:00 AM before breakfast. Metformin 500 mg 2:00 PM and 8:00 PM after food. Atorvastatin 10 mg 9:30 PM. Six days of dose history in a fixed pattern (about 80% taken, some skipped, one no-entry day). Notes: knee pain (2 days ago, shared with family), home BP 132/84 (6 days ago, which creates a reading), dizzy on standing (8 days ago, only me), started Atorvastatin (12 days ago, shared). 14 days of BP, fasting sugar and pulse, mostly by voice and some typed, plus weekly weight. Targets: BP 90–140 / 60–90 and fasting sugar 80–130, set by Dr. Meera Rao. Help contact Ravi Kumar (son). Preferences: Larger text, slow voice. |
| Ravi Kumar (`ravi.demo@example.com`, +91 98765 43212) | Son. Scopes: doses, schedule, notes, vitals. |
| Priya Kumar (`priya.demo@example.com`, +91 98765 43213) | Daughter. Scopes: doses, schedule ("Medicines only"). |
| Dr. Meera Rao (`meera.rao@clinic.example.com`, +91 98765 43220) | General physician, verified. Visits 5 days out: 11:00 Kamala (confirmed, with medicines, knee-pain and BP notes, and vitals), 11:30 Suresh Reddy, 72 (confirmed), 12:15 Lakshmi Iyer, 65 (requested). |
| Suresh Reddy, Lakshmi Iyer | Patients with a small schedule and a few readings, so the clinician screens have real packets |
| Sunita Sharma (Hindi) | Kept from v2, plus a few readings |

### Phase 5: Verification

- [x] `npm run typecheck`, `npm run lint`, `npm run build`
- [x] `cd backend && .venv/bin/pytest` against the Docker stack (`infra/docker-compose.yml`)
- [x] Run the app with demo data and walk every screen at 1440 px and 390 px, in English and Hindi, in light and dark, and at Largest text
- [x] Update the README screenshots list and [implementation status](../revamp/implementation.md)

## Risks

| Risk | Mitigation |
| --- | --- |
| A parsed number lands in the wrong kind (for example "sugar 130/80") | Strict keyword-then-number patterns and plausible ranges. Voice always confirms first. A note-derived reading is visible on the note and goes away with it. |
| Family sees vitals without consent | A separate scope that existing grants do not get automatically. RLS checks it on every read. Tests cover both cases. |
| The new fonts lack Devanagari or Telugu glyphs | The font stack falls back to system Noto fonts. Checked in Hindi and Telugu screenshots. |
| Glass blur costs performance on low-end phones | Blur only on cards and the nav, a solid fallback colour under `prefers-reduced-transparency`, and no blur in reduced-motion mode |
| Translucent surfaces lower contrast | Card backgrounds are at least 74% opaque white over a near-white page, and all text pairs are checked at 4.5:1 or better |

## Verification results

| Check | Result |
| --- | --- |
| Backend suite (`cd backend && .venv/bin/pytest`) against PostgreSQL 16 with AGE and pgvector, and Redis | 76 passed: the 67 v2 tests plus 9 new ones in `tests/test_vitals.py` (parser, vitals CRUD and ranges, note-derived readings, voice confirmation, summary maths, the family vitals scope, the clinician day list and packet vitals, voice speed, and phone sign-in) |
| `ruff check` | Clean |
| `npm run typecheck`, `npm run lint`, `npm run build` | Clean. All 18 routes build. |
| Demo seed (`python -m medimantra.demo --reset`) | Reproduces the design's numbers: 81% adherence (21 of 26), full days on 25, 26 and 28 Nov, BP 128/82, Dr. Meera Rao's day (Kamala 68 confirmed, Suresh 72 confirmed, Lakshmi 65 requested), and Ravi with vitals access while Priya has medicines only |
| Screens at 1440 px and 390 px for the patient, family and clinician roles | Every route renders with no page errors and no failed responses |

Changes from the original plan, made during the build:

- `GET /v2/visits/slots` now returns at most 24 open slots per doctor, so Dr. Rao's denser calendar does not hide the other doctors.
- Get help starts its countdown only after the explicit "Get help" tap on Home (`/help?start=1`). Opening `/help` any other way, for example from a voice command, shows a start button. "Call now" cancels the relay and dials directly, so the contact is not called twice.
- The family view does not show the grant's relationship ("Son" is written from the patient's side), and it has no "Call Kamala" button because no patient phone number is stored.
- The 7-day dose history moved from Today to the Health dashboard, as in the design.
- **Relay calls:** "Call Ravi, I'm having a diabetes issue." The patient confirms, Twilio calls the contact and speaks the message, and the contact's spoken reply is stored and shown as on the way, getting ready, will call or can't come. See [twilio.md](twilio.md).
- "Tap to speak" opens a voice pop-up over the current screen (a modal dialog) instead of going to `/voice`. Listening starts at once, and a confirmed save refreshes the screen underneath. Ask MediMantra on Home, "Say a note" and "Say a reading" open the same pop-up. `/voice` stays as a full page for direct links.
- The packet a patient approved is a snapshot, so the "What the doctor will see" ticks are read-only and the patient can withdraw the packet with "Stop sharing". To change what is shared, the patient changes the visit time and books again.

Remaining: `recharts` is no longer imported anywhere and can be removed from `package.json`. Clinician editing of vital targets and a real SMS or OTP provider are outside v3.
