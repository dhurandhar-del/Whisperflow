# MediMantra

**A voice-first medicine companion for older adults in India.** Patients can check what to take, record a dose and keep dated health notes by speaking Hindi, Telugu or Indian English, or by touch. Family members see only what the patient chooses to share. A doctor sees only the records the patient approves for a visit, and help is always one tap away.

This branch implements **MediMantra v2**, the Python-backed revamp described in [docs/revamp](docs/revamp/README.md). The [implementation status](docs/revamp/implementation.md) maps every part of the design to code and tests. Everything runs on fictional patients, with simulated consultation, call and notification providers.

The **v3 "Glass" UI revamp** (new design system, Health dashboard, Vitals, phone sign-in, richer demo data) is documented in [docs/v3](docs/v3/README.md): HLD, LLD with class diagrams, user flows and the plan with verification results.

> The earlier live deployments (Vercel and Render) still serve the v1 prototype until they are redeployed. v2 needs the Python API, PostgreSQL with Apache AGE and pgvector, and Redis.

<p>
  <img src="docs/screenshots/v2/phone-home.png" width="200" alt="Home: next medicine, Ask MediMantra, Get help" />
  <img src="docs/screenshots/v2/phone-voice-confirm.png" width="200" alt="Voice confirmation repeating the exact medicine and time" />
  <img src="docs/screenshots/v2/phone-today-hindi.png" width="200" alt="Today in Hindi with recorded, due and no-entry states" />
  <img src="docs/screenshots/v2/phone-help-countdown.png" width="200" alt="Get help countdown with the recipient named and a Cancel button" />
</p>

## Contents

- [The problem](#the-problem)
- [What v2 does](#what-v2-does)
- [A tour of the app](#a-tour-of-the-app)
- [Architecture](#architecture)
- [Run it locally](#run-it-locally)
- [Testing and verification](#testing-and-verification)
- [Project layout](#project-layout)
- [MediMantra and Wispr Flow](#medimantra-and-wispr-flow)
- [Limits](#limits)

## The problem

India had **149 million people aged 60 and over in 2022, and is projected to
have 347 million by 2050**, about one person in five
([UNFPA India Ageing Report 2023](https://www.thenationalnews.com/world/asia/2023/09/28/india-un-elderly-population/)).
Most of them manage several long-term medicines. Getting them right is hard:

- **Taking medicines as prescribed is the exception, not the rule.** The WHO
  found that adherence to long-term therapy averages only about 50% even in
  developed countries, and is lower in developing ones
  ([WHO, *Adherence to long-term therapies*, 2003](https://www.who.int/news/item/01-07-2003-failure-to-take-prescribed-medicine-for-chronic-diseases-is-a-massive-world-wide-problem)).
- **Prescriptions are written in code.** `1-0-1`, `BD`, `TDS`, `HS`, `AC`,
  `PC`: shorthand that is obvious to a doctor and opaque to a patient,
  often handwritten.
- **Duplicates and interactions slip through.** Two brands of the same drug
  (Dolo and Crocin are both paracetamol), or a painkiller that clashes with a
  heart tablet, arrive from different doctors on different days.
- **Health apps assume young, English-reading, typing users.** Small text,
  dense screens and English-only labels shut out the people who need help most.
- **Families worry from a distance.** Children living in another city have no
  way of knowing whether a parent took their blood-pressure tablet.

## What v2 does

| Need | Behaviour |
| --- | --- |
| "Did I take it?" | **Today** lists each dose as Recorded, Due, Upcoming, Skipped, or **No entry yet**. "No entry yet" is never shown as a confirmed missed dose. Take, Skip and Undo work by touch, and success appears only after the database commits. |
| Speaking instead of typing | **Ask MediMantra**: push to talk, or type. Predictable phrases are handled by rules; anything else goes to a strict-schema model decision. Before any write, the app repeats the exact medicine and time, and nothing is saved until you confirm. A reply arrives as text first and is spoken separately, with Replay. |
| Remembering symptoms and doctor's words | **Notes**: "Remember that I felt dizzy on Monday" resolves the date and asks you to confirm it. Notes can be searched, edited, deleted and shared. When several notes match, you get a choice. |
| Prescriptions in shorthand | **Set up prescription**: a photo or manual entry gives editable cards. Uncertain fields are highlighted and duplicate ingredients are flagged to check with a clinician. Nothing is published until you approve it. |
| Family from a distance | **Family**: invitations are tied to one email address, work once and expire. Access is read-only and limited to the scopes you pick (doses, schedule, notes). Removing access works immediately. |
| Doctor visits | **Doctor**: pick a slot, preview exactly what the clinician will see, then book. A visit reads Requested until the provider confirms it. The clinician sees only the approved snapshot. |
| Urgent help | **Get help**: a direct call is always available. Automatic contact names the recipient and gives a few seconds to cancel. The screen shows only the outcome the provider actually reports, and simulated calls are labelled as simulated. |
| How do I…? | **Graph RAG** over reviewed app guides: pgvector finds candidates, an Apache AGE hop adds related guides, and up to three sources are cited. Patient data never enters the index. |

## A tour of the app

| | | |
| :---: | :---: | :---: |
| <img src="docs/screenshots/v2/phone-signin.png" width="220" alt="Test sign-in for fictional users" /> | <img src="docs/screenshots/v2/phone-setup-photo-review.png" width="220" alt="Prescription photo review with editable cards" /> | <img src="docs/screenshots/v2/phone-voice.png" width="220" alt="Ask MediMantra" /> |
| **Sign in** through the identity emulator (fictional users only) | **Prescription review** before anything is published | **Ask MediMantra** by voice or text |
| <img src="docs/screenshots/v2/phone-notes.png" width="220" alt="Dated health notes" /> | <img src="docs/screenshots/v2/phone-family-person.png" width="220" alt="Family member's read-only view" /> | <img src="docs/screenshots/v2/phone-doctor-preview.png" width="220" alt="Preview of records shared with the doctor" /> |
| **Notes**, dated and shareable | **Family view**: counts, last refresh, 7-day history and shared notes | **Doctor preview** of exactly what will be shared |
| <img src="docs/screenshots/v2/phone-clinician-packet.png" width="220" alt="Clinician packet" /> | <img src="docs/screenshots/v2/phone-today-dark.png" width="220" alt="Today in dark mode" /> | <img src="docs/screenshots/v2/phone-help-telugu-xlarge.png" width="220" alt="Get help in Telugu at extra-large text" /> |
| **Clinician packet**: patient-reported notes and reviewed prescription entries, each dated | **Dark mode** | **Telugu at extra-large text** |

## Architecture

```mermaid
flowchart TB
    U["Patient · family · clinician"] --> UI["Next.js 16 web UI<br/>role-aware, en / hi / te"]
    UI -- "same-origin /v2/* rewrite" --> API["Python FastAPI<br/>identity · schedules · notes · voice · access · visits · help"]
    API --> PG[("PostgreSQL 16<br/>RLS, outbox, audit")]
    API --> R[("Redis<br/>rate limits, voice lease, static audio")]
    API --> AI["OpenAI<br/>transcribe · decide · speak · embed · vision"]
    API --> RET["Retrieval role<br/>pgvector + Apache AGE"]
    RET --> PG
    PG --> W["Python workers<br/>extraction · reminders · bookings · help dispatch"]
    W --> SIM["Simulated consultation, call and notification adapters"]
```

- **The database enforces access.** There are three runtime roles: `mm_api`, `mm_worker` and `mm_retrieval`. None of them owns a table or has BYPASSRLS. Every request runs in one transaction with a transaction-local actor, and the policies deny by default.
- **Writes the model suggests are proposals.** The model can propose an intent; Python resolves IDs within the patient's scope. A confirmation locks the target, rechecks its revision, claims the request key, writes the change and its audit row, and builds the reply from the committed rows.
- **Workers lease jobs from an outbox.** They use `FOR UPDATE SKIP LOCKED`, back off with jitter and send failures to a review queue. An uncertain urgent call is held, never retried silently.
- Details are in the [HLD](docs/revamp/hld.md), [LLD](docs/revamp/lld.md) and [flows](docs/revamp/flows.md).

## Run it locally

You need Docker, [uv](https://docs.astral.sh/uv/), Node 22 and, for real voice and photos, an OpenAI API key.

```bash
# 1. PostgreSQL 16 with Apache AGE + pgvector, and Redis
cd infra && docker compose up -d --build && cd ..

# 2. Backend: configure, migrate (creates the roles), publish the guide graph
cd backend
cp .env.example .env            # set OPENAI_API_KEY, or MM_MODEL_PROVIDER=fake to run offline
uv sync
uv run python -m medimantra.migrate
uv run python -m medimantra.retrieval.publish
uv run uvicorn medimantra.main:app --port 8000      # API
uv run python -m medimantra.workers.runner           # worker, in a second terminal
cd ..

# 3. Web UI
cp .env.example .env            # API_ORIGIN=http://localhost:8000
npm install && npm run dev      # http://localhost:3000
```

Sign in with any email address; the identity emulator issues tokens for fictional users. Two simulated clinicians are seeded: `asha.rao@clinic.example.com` and `vikram.sethi@clinic.example.com`. To run the API and worker in containers too, use `docker compose --profile app up -d --build` in `infra/`. The interactive API reference is at <http://localhost:8000/v2/docs>.

## Testing and verification

| Command | What it proves |
| --- | --- |
| `cd backend && uv run pytest` | 67 acceptance tests against real PostgreSQL, AGE, pgvector and Redis. They cover cross-account denial with the real database roles, invitation reuse and expiry, revocation, voice confirmation, stale and expired proposals, retries with the same request key, slot conflicts, cancel-versus-dispatch races, duplicate and out-of-order webhooks, Graph RAG and its fallbacks, and reminder rechecks. |
| `uv run python scripts/verify_live.py` | A live speech round trip (TTS → STT → decision) in English, Hindi, Telugu and Hinglish. The latest run got 10 of 10. |
| `uv run python scripts/benchmark.py` | The delivery-plan load gate: 100 concurrent sessions reading Today (p95 853 ms on a laptop) and 10 simultaneous voice turns. |
| `npm run typecheck && npm run lint && npm run build` | The web UI. All three also run in CI. |

CI ([`.github/workflows/ci.yml`](.github/workflows/ci.yml)) runs the frontend checks and the full backend suite against the AGE + pgvector image, builds the API image, and fails if any `.env` file is committed.

## Project layout

```
.
├── app/, components/, lib/   # Next.js UI (thin client; lib/api.ts, lib/i18n.ts)
├── proxy.ts                  # signed-out visitors -> /signin
├── backend/
│   ├── migrations/           # schema, RLS policies, AGE graph
│   ├── src/medimantra/       # identity, schedules, memory, voice, retrieval,
│   │                         # access, visits, help, workers, providers
│   ├── tests/                # acceptance suite
│   └── scripts/              # live verification, benchmark, fixtures
├── infra/                    # docker compose: Postgres (AGE + pgvector), Redis, API, worker
├── docs/revamp/              # PRD, HLD, LLD, flows, delivery plan, implementation status
└── docs/v3/                  # Glass UI revamp: HLD, LLD, user flows, plan
```

## MediMantra and Wispr Flow

This repository began life as **Whisperflow**: voice-to-text tooling on
OpenAI speech models and Supabase. MediMantra grew out of that foundation,
and shares its core belief with [Wispr Flow](https://wisprflow.ai), the
voice-dictation product: **for many people, speaking is a better interface
than typing.**

**How Wispr Flow has proven that belief.** Wispr Flow turns natural speech
into clean, polished text in any app. Its growth shows that voice-first
computing has gone mainstream:

- **Adoption.** By January 2026 it was used inside **270 Fortune 500
  companies**, with users and annual recurring revenue growing **40% month
  over month**. Its Android waitlist drew **375,000 verified sign-ups in under
  a week** (February 2026)
  ([Reworked](https://www.reworked.co/ai-platforms/wispr-hits-2b-valuation-launches-canto-voice-model/)).
- **Investment.** $81 million raised by November 2025
  ([Pulse 2.0](https://pulse2.com/wispr-25-million-series-a-extension/)),
  then a **$280 million Series B at a $2 billion valuation**, led by Menlo
  Ventures (August 2026), for $361 million in total
  ([Reworked](https://www.reworked.co/ai-platforms/wispr-hits-2b-valuation-launches-canto-voice-model/)).
- **Reach.** It supports **100+ languages, including Hinglish**, and positions
  itself as an accessibility tool for people with motor impairments,
  Parkinson's, arthritis, RSI, dyslexia, ADHD and visual challenges
  ([Wispr Flow](https://wisprflow.ai/post/revolutionizing-accessibility-tools),
  [VoiceAI Space](https://www.voiceaispace.com/tool/wispr-flow)). Its *Canto*
  speech model is trained for noisy rooms and mixed-language speech.

**Why that matters here.** An elderly patient in India is the extreme case of
the user Wispr Flow serves. Their hands may shake, a phone keyboard may be in
an unfamiliar script, and they may speak Hindi and English in the same
sentence. MediMantra applies the same "speak, don't type" principle to one of
the highest-stakes daily tasks there is:

| Wispr Flow principle | In MediMantra |
| --- | --- |
| Voice as the primary input | Ask MediMantra: ask about your medicines, or say you took one, out loud. |
| Works in the user's own language, including mixed language | Replies always in the patient's language. The speech-to-text language is a hint, not a constraint, so code-mixed Hindi-English still works. |
| Accessibility first | 18px base text, 56px touch targets, high contrast, full-screen reminders, no typing needed for daily use. |
| Speech cleaned into intent | The transcript becomes an *action*: the right doses marked taken, checked against the schedule. |

**To be clear:** MediMantra does not use Wispr Flow's software or API. Its
speech runs on OpenAI's `gpt-4o-transcribe` and `gpt-4o-mini-tts`. Wispr has
said it plans to open API access to third-party developers
([Pulse 2.0](https://pulse2.com/wispr-25-million-series-a-extension/)). A
noise-robust, mixed-language model like Canto would suit elderly homes, where
the TV is often on in the background, and is a natural future integration.

**The impact this approach creates.** Voice-first design moves health tech
from "for people who can use apps" to "for people who can talk". In a country
heading for 347 million older adults, that is the difference between an app
that helps the people who need it and one they can't use.

## Limits

- **Not a medical device.** The assistant keeps records and helps you find your way around the app. It never prescribes and never diagnoses.
- **Identity is the emulator for now.** A managed OIDC provider is a configuration change (`MM_IDP_*`).
- **Providers are simulated.** Real consultation, call relay and notification vendors are stage 4 of the [delivery plan](docs/revamp/technical.md), after the privacy, accessibility and operational sign-offs.
- **Dose logs are self-reported records.**

## License

[MIT](LICENSE)
