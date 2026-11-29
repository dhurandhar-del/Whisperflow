# High-level design

## System architecture

[Open the rendered system architecture SVG](diagrams/system-architecture.svg)

```mermaid
flowchart TB
    U["Patient · family · clinician"] --> UI["Next.js web UI<br/>role-aware and accessible"]
    UI --> GW["Same-origin ingress<br/>TLS, request limits, session cookie"]
    GW --> API["Python FastAPI<br/>identity, care, voice and sharing"]
    API --> AUTH["Managed identity provider"]
    API --> PG[("PostgreSQL<br/>care records, access policy, outbox")]
    API --> CACHE[("Redis<br/>quotas and public prompt cache")]
    API --> AI["OpenAI<br/>transcription, Responses, speech"]
    API --> RET["Python retrieval<br/>bounded candidates and source checks"]
    RET --> VEC[("pgvector<br/>published guide chunks")]
    RET --> AGE[("Apache AGE<br/>published guide relationships")]
    VEC --- PG
    AGE --- PG
    PG --> WORK["Python workers<br/>lease, retry and reconcile"]
    WORK --> AI
    WORK --> EXT["Consultation, notification and call adapters"]
    EXT --> GW
```

The PostgreSQL, pgvector, and AGE nodes in the diagram are logical views of one PostgreSQL deployment. Use a separate database role and connection pool for public knowledge retrieval. Verify both extensions, the PostgreSQL major version, and AGE session-loading permissions on the selected host before migration. If the existing database host cannot run both extensions, move the target stack to a compatible host. Preserve the current deployment during development.

## Service boundaries

| Component | Owns | Design choice |
| --- | --- | --- |
| Next.js | UI, localization, browser microphone, responsive layout | Keep the prototype's navigation and accessibility cues. Route browser API requests through the same origin. |
| FastAPI | Authorization, care records, voice intent and confirmation, provider contracts | Start with a modular monolith. Keep API instances stateless and use Python for all domain operations. |
| PostgreSQL | Identity mapping, grants, schedules, notes, appointments, audit events, outbox | Use transactions for changes that must succeed together. Derive patient and account scope from the authenticated request. |
| Apache AGE and pgvector | Relationships and semantic retrieval for reviewed app and care-navigation guides | Store published, non-personal material and its stable source IDs. Patient facts come from authorized SQL reads. |
| Redis | Distributed request counters, short-lived concurrency leases, and approved public prompt audio | Key by locale, content version, and voice for shared audio. Never put health notes, raw audio, or authorizations in the shared cache. |
| Python workers | Guide publishing, reminder planning, delivery, cleanup, reconciliation | Poll and lease jobs from PostgreSQL initially. Scale worker replicas independently from the API. |

## Voice and Graph RAG

Voice is push-to-talk over HTTPS. A bounded recording goes to OpenAI transcription. Python handles predictable queries and uses the OpenAI Responses API with a strict decision schema for ambiguous language. The model can propose an intent and entities. Python resolves exact IDs, applies permissions, and returns a structured response or a proposal awaiting confirmation. Send text first. Fetch OpenAI speech as a separate, interruptible request. Start with configured OpenAI transcription, a small Responses model, and a configured OpenAI speech voice. Verify Hindi, Telugu, and mixed-language performance before selecting model versions for the pilot. [OpenAI transcription](https://developers.openai.com/api/docs/guides/speech-to-text) · [Structured Outputs](https://developers.openai.com/api/docs/guides/structured-outputs?api-mode=responses) · [Text to speech](https://developers.openai.com/api/docs/guides/text-to-speech)

Keep retrieval in two lanes.

- For patient facts, use the reviewed schedule, chronological notes, and permitted dose history from PostgreSQL. Date, medicine, and account constraints apply before results are returned. A note search can offer multiple dated records. Graph results cannot change a schedule, infer an interaction, or choose an emergency contact.
- For guide questions, map the utterance to an allowed public query such as “how to share a note.” Embed that sanitized phrase, retrieve up to five chunks from pgvector, expand one relationship hop in AGE, then rank and return up to three active sources. Use the current guide version throughout. Fall back to curated keyword search and canonical edge rows when the graph or embedding provider is unavailable. Suppress guidance when no source passes validation.

Initial guide nodes represent HelpTopic, GuideArticle, and AppAction. Relationships include EXPLAINS, RELATED_TO, and NEXT_STEP. Store canonical content and edges in SQL and publish a version only after vector and graph materialization pass verification. Keep embeddings and graph IDs reproducible. Future patient-specific semantic retrieval requires a separate privacy and quality decision. [Apache AGE manual](https://age.apache.org/age-manual/master/index.html) · [pgvector](https://github.com/pgvector/pgvector) · [OpenAI embeddings](https://developers.openai.com/api/docs/guides/embeddings)

## Trust boundaries and failure isolation

- Keep the browser on a same-origin path with secure, HTTP-only session cookies, origin checks for mutations, and rate limits. The API validates the session and enforces access on each record. Route providers through narrowly scoped adapters. Validate webhook signatures over the raw body before accepting events.
- Use TLS and encrypted managed storage and backups. Separate runtime, migration, worker, and retrieval credentials. Strip identifiers and health content from request logs, traces, error monitoring, and metrics. Private responses use no-store cache controls.
- Minimize what is sent to model providers. Avoid raw audio retention by the application. Validate vendor retention, logging, and regional processing settings before any real patient data. Review provider contracts and consent language before the pilot.
- Keep Today, notes, and manual actions available during any model outage. Degrade guide search when AGE or pgvector is unhealthy. When Redis fails, apply conservative ingress limits and shed costly model requests if distributed limits cannot be enforced. Keep read-only and low-risk touch flows available when the database is healthy.
- Keep urgent touch access independent of speech and guidance. Use a direct native call option when available. A provider outage or missing acknowledgment must never display a successful connection.

## Capacity plan

Deploy the API, workers, Redis, and database close together in an approved region. Start with bounded pools, strict external-call deadlines, and per-account voice concurrency of one. Cap audio at 30 seconds and 4 MiB at ingress for the pilot. Size the general pool from the database connection budget across replicas and leave headroom for migrations and recovery. Scale FastAPI on sustained concurrency and workers on queue age. Start with exact vector search for the small guide corpus and benchmark before adding approximate indexes. Track p50 and p95 by stage, provider errors, queue age, and cost per successful voice task. Proposed performance and operational gates are in the [delivery plan](technical.md).
