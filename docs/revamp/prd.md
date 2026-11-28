# Product requirements

## Problem and intended outcome

Between appointments, an older adult may have to remember whether they took a tablet, when a symptom started, or what the doctor said last time. In Lucknow, a patient can look at a pill strip after dinner and still be unsure. Calling her son in another city helps them talk through it, but neither has a reliable record. MediMantra gives the patient a way to check, remember, and reach help in their own language. The family can see the portions the patient chooses to share.

## Users and settings

| User | Typical setting | Main need |
| --- | --- | --- |
| Older adult managing care | At home, using a small or shared phone, sometimes with a TV running | Ask a question, hear a short answer, and confirm an action with minimal navigation |
| Family caregiver | Checking in from work or another city | See what has been recorded and when it was updated, with the patient's permission |
| Clinician | Preparing for an appointment or remote visit | Review the records the patient selected, with dates and source information |

Support Hindi, Telugu, and Indian English at launch. Test regional accents, slower speech, pauses, and code-switching. A person may say “Maine evening wali Telma le li” and expect a reply in Hindi. Adapt density through role and user preference. Offer larger text and a simplified view to any age group.

## Interaction design

- The patient home shows the next scheduled item, one primary Ask MediMantra button, and an accessible Get help action. Secondary navigation leads to Today, Notes, Doctor, and Family. Prescription setup opens from Today. On small screens, prioritize Today, Notes, Doctor, and Family in the bottom navigation.
- Use 56 px primary controls, strong contrast, visible focus, meaningful labels, and support for zoom, screen readers, and keyboard navigation. Keep touch alternatives for every critical voice task. Offer Replay and show the same information in text.
- Pair small transitions with real state changes. Use a short listening indicator and a saved-state transition. Honor reduced motion, retain status text, and avoid decorative motion on urgent screens.
- The family panel opens with the selected person, the last refresh time, and today's recorded, overdue, and upcoming counts. Put seven-day history below the summary with a table alternative. Use words and icons as well as color. Distinguish no entry from a confirmed missed dose. Show shared notes only when both the grant and the note permit it.
- The clinician view shows the time of the visit and the patient's selected records. Label patient-reported notes and reviewed prescription entries. Keep summaries linked to source dates and records.

## Functional acceptance criteria

| Area | Required behavior |
| --- | --- |
| Prescription review | Accept a photo or manual entry. Present extracted names, instructions, and times in editable cards. Require review before publishing. Surface possible duplicates as items to check with a clinician. |
| Voice and reminders | Show Listening, Processing, and the transcript when available. Answer from today's reviewed schedule. Before a voice write, repeat the exact medicine and time. Show success only after the database commits. Support Undo and a manually accessible dose list. |
| Persistent health memory | Confirm a spoken note and its date before saving. Let the patient retrieve, edit, delete, and share it. Offer a choice when a query matches multiple notes. Confirm whether a relative date such as “Monday” resolves to the intended date. |
| Family access | Let patients invite an authenticated family member, preview scopes, and revoke access. A second account cannot use the invitation link once it expires or is accepted. Family access starts read-only. |
| Doctor assist and teleconsultation | Show times in the patient's language and time zone, then preview the records to share. A slot conflict returns current options. Distinguish requested, confirmed, canceled, and failed. A live provider requires verified clinicians and a separate operational review. |
| Urgent help | Make touch and voice entry points easy to find. A configured automatic-contact path identifies the recipient and offers Cancel before relay. Show the result the provider actually reports. Demo calls are simulated and labeled. Keep a direct native-call option in the connected pilot. |
| Weak connections | Distinguish a failed request from an unsaved action. Retry using the same request key where applicable. Keep sensitive drafts in memory for the active session and show alternatives when the microphone, speech provider, or network is unavailable. |

The assistant handles recordkeeping and navigation. Clinical decisions stay with clinicians. It never generates a new prescription or interprets a note as a diagnosis.

## Pilot and launch gates

- Reach 100 patients and up to 100 caregivers in a 12-week supervised pilot. Use 1,000 patients and up to 1,000 caregivers as a first-year planning target contingent on pilot results.
- Compare the first two weeks of participants' usual routines with the final four weeks of use. Target 30% fewer self-reported episodes of uncertainty about whether a dose was taken.
- Target at least 80% of enrolled patients independently checking a dose and confirming a test log after onboarding. Report the denominator and results by language, device, and task. Also record correction rates and caregiver check-in time.
- Require zero cross-account disclosures or unconfirmed wrong-dose writes in the release acceptance suite. Pause enrollment for a confirmed cross-account disclosure, a wrong-dose write that could mislead a patient, or a falsely reported emergency connection.
- Readiness requires privacy and accessibility review, verified urgent-help behavior on pilot devices, and a tested recovery path. Treat dose logs as self-reported records when interpreting outcomes.

The main risk is that a confident spoken reply can make a wrong record sound trustworthy. Require confirmation for high-impact actions, revalidate data server-side, and build the patient-visible receipt from committed results.
