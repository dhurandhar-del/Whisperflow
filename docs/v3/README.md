# MediMantra v3: "Glass" UI revamp

Status: written 29 November 2026, implemented on `main` in the same change set.

Source design: `MediMantra UI design (1).html` at the repository root, a bundle of 17 screens at 1440 px:
Sign in, Home, Tap to speak (listening), Voice confirm, Today, Add prescription, Health dashboard, Vitals tracking, Notes, Doctor visit, Family sharing, Get help, Settings, Family people, Family person (Kamala), Clinician visits, Clinician visit prep.

v3 keeps the v2 architecture ([v2 docs](../revamp/README.md)): Next.js renders the screens, and FastAPI owns all data and authorization behind PostgreSQL row-level security. v3 changes three things:

1. **A new design system** (pink and green, translucent "glass" cards, Atkinson Hyperlegible and Sora typefaces, a floating pill navigation with a central *Tap to speak* button). It replaces the teal v2 theme on every screen.
2. **Two new patient features the design introduces**: a *Health dashboard* (7-day adherence, notes and vitals) and *Vitals tracking* (blood pressure, sugar, pulse and weight, entered by voice, by typing, or picked up from a note).
3. **Richer backfilled demo data** so every screen in the design has real records behind it: Kamala Devi's family (Ravi and Priya), Dr. Meera Rao's clinic day, and two weeks of readings.

| Document | What it covers |
| --- | --- |
| [High-level design](hld.md) | Context, containers, screen-to-API map, new modules, consent model, design-system architecture |
| [Low-level design](lld.md) | Class diagrams (backend and frontend), data model additions, API contracts, parsing rules, state machines |
| [User flows](flows.md) | Every patient, family and clinician journey in the design, with failure paths |
| [Plan](plan.md) | Work breakdown, screen-by-screen mapping, backfilled data, verification and risks |
| [Calling through Twilio](twilio.md) | Browser calls with no phone and alert calls via Twilio: setup, security and troubleshooting |
| [Calling through Amazon Connect](amazon-connect.md) | Browser calls with no phone, alert calls, flows, IAM and setup steps |
