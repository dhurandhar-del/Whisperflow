# MediMantra v2 design

Status: design written 28 November 2026. Delivery stages 0–3 are implemented on this branch: see [implementation status](implementation.md) for where each part lives and how it was verified.

Reference baseline: [Whisperflow feature/medimantra branch](https://github.com/r-rishit27/Whisperflow/tree/feature/medimantra), local checkout at ec14005.

| Document | What it covers |
| --- | --- |
| [Product requirements](prd.md) | Users, senior-first experience, feature scope, pilot measures, and launch gates |
| [High-level design](hld.md) | System diagram, service boundaries, data stores, Graph RAG, security, and scale |
| [Low-level design](lld.md) | PostgreSQL entities, API contracts, transaction rules, and failure states |
| [Flow diagrams](flows.md) | Voice, prescription review, Graph RAG, family sharing, consultation, and urgent help |
| [Technical delivery and operations](technical.md) | Implementation order, data pipelines, rollout, verification, and runbooks |
| [Implementation status](implementation.md) | What is built, where it lives, test and live verification results, and what remains for the pilot |

Open the [rendered diagram gallery](diagrams/README.md) to view or download all seven SVGs.

## Current prototype and proposed scope

The current repository uses Next.js for both the interface and server logic. It supports prescription scanning and review, dose reminders while the app is open, a schedule-grounded voice assistant in English, Hindi, and Telugu, and a family dashboard. Voice recognition, model interpretation, and speech synthesis run serially. The baseline includes a share-code access path and can record a model-matched dose without a separate confirmation step. Start from the [prototype README](../../README.md), [voice route](../../app/api/voice/route.ts), [assistant](../../lib/assistant.ts), [schema](../../schema.sql), and [family screen](../../app/family/%5Bcode%5D/page.tsx).

V2 keeps the interface as a design reference and moves domain logic, authorization, provider integrations, and background pipelines into Python. PostgreSQL remains authoritative. Apache AGE supplies the PostgreSQL graph layer, pgvector supplies vector retrieval, and Redis handles expiring data. Persistent health notes, doctor preparation, teleconsultation, scoped family access, and an urgent-help flow are proposed V2 features.

The first build uses fictional patients and simulated consultation, call, and notification providers. A live pilot requires the gates in the [PRD](prd.md) and [delivery plan](technical.md).
