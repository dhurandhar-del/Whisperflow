# End-to-end flow diagrams

The [high-level system diagram](hld.md#system-architecture) shows deployment boundaries. These diagrams show what crosses them during a user task.

The [rendered diagram gallery](diagrams/README.md) includes downloadable SVGs for each flow.

## Voice query, clarification, confirmation, and undo

```mermaid
sequenceDiagram
    actor Patient
    participant UI as Next.js
    participant API as Python API
    participant AI as OpenAI
    participant DB as PostgreSQL

    Patient->>UI: Tap to speak, ask or report, tap Done
    UI->>API: Audio or text with session and locale
    opt Audio supplied
        API->>AI: Bounded recording for transcription
        AI-->>API: Transcript or failure
    end
    opt Intent needs model interpretation
        API->>AI: Minimal text and structured intent schema
        AI-->>API: Proposed intent and entities
    end
    API->>DB: Read authorized schedule or note candidates
    alt No usable recording or ambiguous match
        API-->>UI: Show retry or read out concrete choices
        Patient->>UI: Correct the name or time
        UI->>API: Clarification with proposal reference
        API->>DB: Resolve the updated target within scope
    end
    alt Read-only question
        API-->>UI: Reply text from verified rows
    else Write with exact target
        API-->>UI: Preview and short-lived proposal
        Patient->>UI: Confirm by speech or touch
        UI->>API: Proposal ID with request key
        API->>DB: Lock and recheck scope, revision and expiry
        DB-->>API: Committed result or stale state
        API-->>UI: Actual outcome, plus Undo on success
    end
    opt Speech available
        UI->>API: Request speech separately
        API->>AI: Synthesize reply
        API-->>UI: Stream audio with Replay control
    end
```

## Prescription review and reminder delivery

```mermaid
flowchart TD
    A["Upload a prescription or enter it manually"] --> B{"Use image extraction?"}
    B -- Yes --> C["Bounded encrypted draft and OCR job"]
    C --> D["Python worker extracts candidate schedule"]
    D --> E{"Extraction usable?"}
    E -- No --> F["Ask for clearer photo or manual entry"]
    E -- Yes --> G["Review editable cards and uncertain fields"]
    B -- No --> G
    F --> G
    G --> H["Patient approves the exact schedule"]
    H --> I["Publish version and outbox row atomically"]
    I --> J["Generate occurrences and reminder jobs"]
    J --> K{"Current version and valid channel consent?"}
    K -- Yes --> L["Deliver minimal reminder and store outcome"]
    K -- No --> M["Suppress stale or unauthorized reminder"]
```

## Graph RAG publication and query

```mermaid
flowchart TB
    subgraph Publish["Publication pipeline"]
        A["Reviewed app guidance"] --> B["Version, chunk and link"]
        B --> C["Embed chunks in pgvector"]
        B --> D["Project relationships into Apache AGE"]
        C --> E["Verify coverage and publish version"]
        D --> E
    end
    subgraph Serve["Request pipeline"]
        F["User asks an app guidance question"] --> G["Map to an allowed generic query"]
        G --> H["Top five vector candidates"]
        H --> I["Expand one graph hop"]
        I --> J["Rank and verify active sources"]
        J --> K["Cite up to three sources or say none found"]
        H -. Provider unavailable .-> L["Keyword and canonical edge fallback"]
        I -. Graph unavailable .-> L
        L --> J
    end
    E --> H
```

## Family access and doctor preparation

```mermaid
flowchart TD
    P["Authenticated patient"] --> W{"Choose who to share with"}
    W -- Family --> S["Choose family member and scopes"]
    S --> I["Send expiring, recipient-bound invitation"]
    I --> A["Family signs in and accepts"]
    A --> F["Authorize each dashboard read"]
    F --> G["Show allowed history and selected notes"]
    G --> R["Revocation blocks future reads"]
    W -- Clinician --> T["Pick a consultation slot"]
    T --> U["Preview and consent to specific records"]
    U --> X{"Slot and selected revisions still current?"}
    X -- No --> T
    X -- Yes --> Y["Reserve slot and request provider booking"]
    Y --> Z{"Provider outcome"}
    Z -- Confirmed --> C["Confirm visit and make packet available"]
    Z -- Failed --> N["Release slot and show retry or alternatives"]
    Z -- Unknown --> Q["Show pending and reconcile"]
```

## Urgent help

```mermaid
flowchart TD
    A["Tap Get help or clearly ask to call"] --> B["Show direct native call option"]
    B --> C{"Use configured automatic contact?"}
    C -- No --> D["Open native dialer when user chooses"]
    C -- Yes --> E["Read recipient aloud and show Cancel countdown"]
    E --> F{"Cancellation before dispatch claim?"}
    F -- Yes --> G["Canceled"]
    F -- No --> H["Dispatch through approved relay or demo simulator"]
    H --> I{"Verified provider outcome"}
    I -- Connected --> J["Show connected and identify recipient"]
    I -- Failed --> K["Show failure and direct call options"]
    I -- Unknown --> L["Show unconfirmed and keep native options visible"]
```

A device or browser can fail to place a native call. Opening the dialer is therefore a separate outcome from receiving a verified connection receipt.
