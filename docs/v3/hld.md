# High-level design (v3)

## 1. Context

```mermaid
flowchart LR
    P(["Patient<br/>Kamala, 68"]) -- "voice and touch" --> MM["MediMantra"]
    F(["Family<br/>Ravi, Priya"]) -- "read-only, scoped" --> MM
    C(["Clinician<br/>Dr. Meera Rao"]) -- "approved packet only" --> MM
    MM -- "transcribe, decide, speak" --> OAI["OpenAI"]
    MM -- "book visit, place help call" --> SIM["Consultation and call adapters<br/>(simulated in demo)"]
    MM -- "sign-in" --> IDP["Identity provider<br/>(emulator in demo)"]
```

The three roles are unchanged from v2. The patient owns every record. Family members see only the scopes the patient granted. A clinician sees only the packet the patient approved for a confirmed visit.

## 2. Containers

```mermaid
flowchart TB
    subgraph Browser
        UI["Next.js 16 app<br/>server components + client islands<br/>Glass design system"]
    end
    subgraph Edge["Same origin"]
        RW["Next rewrites<br/>/v2/* and /dev-idp/* → API"]
    end
    subgraph API["FastAPI modular monolith"]
        ID["identity<br/>+ phone OTP (emulator)"]
        SCH["schedules"]
        MEM["memory (notes)"]
        VIT["vitals  ★ new"]
        HLT["health summary  ★ new"]
        VOI["voice<br/>+ log_vital intent ★"]
        ACC["access (family)"]
        VIS["visits<br/>+ vitals in packet ★"]
        HLP["help"]
        RET["retrieval (Graph RAG)"]
    end
    subgraph Data
        PG[("PostgreSQL 16<br/>RLS, AGE, pgvector")]
        RD[("Redis<br/>rate limits, OTP codes ★, TTS cache")]
    end
    WK["Workers<br/>outbox, reminders, visit booking, help dispatch"]

    UI --> RW --> API
    API --> PG
    API --> RD
    WK --> PG
    VOI --> OAI["OpenAI"]
    WK --> SIM["Provider adapters"]
```

★ marks what v3 adds. Everything else is v2 code that v3 reuses unchanged or extends.

## 3. Screen-to-API map

| Design screen | Route | Reads | Writes |
| --- | --- | --- | --- |
| Sign in | `/signin` | none | `POST /dev-idp/phone/start`, `POST /dev-idp/phone/verify` ★, `POST /v2/session` |
| Home | `/` | `/v2/today`, `/v2/health/summary` ★, `/v2/visits`, `/v2/family/sharing`, `/v2/help/contacts` | `POST /v2/doses/{id}/events` |
| Tap to speak, Voice confirm | `/voice` | none | `POST /v2/voice/turns`, `POST /v2/voice/proposals/{id}/confirm` |
| Today | `/today` | `/v2/today` | dose events |
| Add prescription | `/today/setup` | `/v2/jobs/{id}` | drafts, publish |
| Health dashboard ★ | `/health` | `/v2/health/summary` | none |
| Vitals ★ | `/health/vitals` | `/v2/vitals`, `/v2/health/summary` | `POST /v2/vitals`, `DELETE /v2/vitals/{id}` |
| Notes | `/notes` | `/v2/notes` (now with `shared_with`, `vitals`) | notes CRUD |
| Doctor visit | `/doctor` | `/v2/visits`, `/v2/visits/slots` | preview, book (now with `include_vitals`) |
| Family sharing | `/family` | `/v2/family/sharing` | invites, grants |
| Get help | `/help` | `/v2/help/contacts` | help attempts |
| Settings | `/settings` | `/v2/me`, `/v2/help/contacts` | `PATCH /v2/me/preferences` (now `voice_speed`) |
| Family people | `/` (family role) | `/v2/me`, `/v2/today?patient_id=` | none |
| Family person | `/people/[id]` | `/v2/today`, `/v2/health/summary`, `/v2/notes` with `patient_id` | none |
| Clinician visits | `/clinician` | `/v2/clinician/visits` (now includes requested, age, record count) | none |
| Clinician visit prep | `/clinician/visits/[id]` | `/v2/visits/{id}/packet` (now with vitals and per-day doses) | none |

## 4. New and changed backend modules

| Module | Responsibility | Notes |
| --- | --- | --- |
| `vitals` ★ | Store and list readings (BP, sugar, pulse, weight); parse readings from text; target bands | Owner writes. Family reads with the new `vitals` scope. Readings found in a note are stored with `source = note` and linked to it. Deleting or editing the note removes or replaces them. |
| `health` ★ | One read model for the dashboard: adherence by day, full days, notes this week, latest vitals with series | Each section is returned only if the caller may read it (owner, or the matching family scope). Otherwise the section is `null`. |
| `voice` | New `log_vital` intent and `save_vital` proposal | Same confirm-before-write rule as doses and notes. The confirm transaction writes the reading. |
| `visits` | Packet may include vitals and a per-day dose table | Captured in the same booking transaction as the rest of the snapshot, so the clinician dashboard shows only what was approved. |
| `visits` (clinician) | Clinic day list includes requested visits, patient age and shared-record count | Served by a narrow `SECURITY DEFINER` function scoped to the signed-in clinician. Packet contents still need a confirmed visit. |
| `identity` | Profile gains `voice_speed` and `birth_year`. Emulator gains phone + one-time-code sign-in. | The phone flow exists only where the emulator is enabled. A managed provider replaces it in production. |

## 5. Consent and access model

```mermaid
flowchart LR
    subgraph Patient-owned records
        D["Doses"]
        S["Schedule"]
        N["Notes<br/>(each note: shared_with_family)"]
        V["Vitals ★"]
    end
    G{{"Grant scopes<br/>doses · schedule · notes · vitals ★"}}
    D --> G
    S --> G
    N --> G
    V --> G
    G --> FAM["Family member<br/>read-only"]
    PK{{"Visit packet<br/>patient ticks each item"}}
    D --> PK
    S --> PK
    N --> PK
    V --> PK
    PK --> CL["Clinician<br/>confirmed visit only"]
```

- `vitals` is a new grant scope. Existing grants keep their scopes. The Family screen lets the patient add it.
- A note shows "Shared with Ravi" or "Shared with Dr. Rao" from real state: active family grants with the `notes` scope while the note is shared, and active, unrevoked visit packets that contain the note. The screen never shows a label without the data behind it.
- The health summary and clinician dashboard are read models over the same RLS-protected tables. They add no new path around policy.

## 6. Design-system architecture

```mermaid
flowchart TB
    T["globals.css tokens<br/>@theme: rose, leaf, ink, line, glass<br/>light + dark"] --> P["Primitives (components/ui.tsx)<br/>Glass, Chip, Btn, PageTitle, Stat, Notice"]
    F["next/font<br/>Atkinson Hyperlegible (body)<br/>Sora (display)"] --> P
    P --> L["Layout shell (app/layout.tsx)<br/>Header · ambient orbs · PillNav"]
    P --> C["Charts (components/charts.tsx)<br/>AdherenceRing, StackedDays, Sparkline, BpChart"]
    L --> S["Screens"]
    C --> S
```

- **Tokens** in `app/globals.css`: rose `#9C3560` (brand and links), leaf `#2E9A60 → #1F6E43` (primary action gradient), coral `#A1352A` on `#FFE9E4` (help and due), plum ink `#2A2330`, muted `#6B5F68`, line `#F1DDE4`, page `#FFF8FA`. A dark variant keeps the same contrast pairs.
- **Accessibility carried over from v2**: 18 px base text, 56 px minimum targets, visible focus, text-size preference (Large, Larger, Largest), reduced motion that also stops the decorative orbs and chart animations, a table alternative under every chart, and status shown as words and icons as well as colour.
- **Navigation**: one floating pill. Patient: Home, Today, *Tap to speak*, Health, Notes. Doctor, Family, Help and Settings are reached from Home tiles and the header. Family: People, Settings. Clinician: Visits, Settings. On phones the pill spans the width and labels shrink, but the mic stays the largest target.

## 7. Deployment

There are no new services. The migration adds tables and columns and is idempotent (see [LLD §3](lld.md#3-data-model-additions)). Amplify rebuilds the frontend on push. On EC2, run `migrate`, then `python -m medimantra.demo --reset` to load the v3 demo data. Fonts are self-hosted at build time by `next/font`, so the page makes no runtime request to Google.
