"""Who can actually see each note, derived from live state, for the owner's
chips ("Shared with Ravi", "Shared with Dr. Rao", "Only me")."""

from __future__ import annotations

from psycopg import Cursor


def share_labels(cur: Cursor, patient_id, notes: list[dict]) -> dict:
    """{note_id: [{"kind": "family"|"clinician", "name": str}]} for the owner.

    Family: active grants with the notes scope, for notes shared with family.
    Clinician: live, unrevoked packets on requested or confirmed visits that
    carry the note."""
    if not notes:
        return {}
    cur.execute(
        "select mm.account_label(g.grantee_account) as name from grants g"
        " where g.patient_id = %s and g.revoked_at is null and 'notes' = any(g.scopes) order by g.created_at",
        (patient_id,),
    )
    family = [r["name"] for r in cur.fetchall()]
    ids = [str(n["id"]) for n in notes]
    cur.execute(
        "select distinct n->>'id' as note_id, pr.display_name as name"
        " from visit_packets vp join appointments a on a.id = vp.appointment_id"
        " join providers pr on pr.id = a.provider_id,"
        " jsonb_array_elements(coalesce(vp.snapshot->'notes', '[]'::jsonb)) n"
        " where vp.patient_id = %s and vp.revoked_at is null and vp.expires_at > now()"
        " and a.status in ('requested', 'confirmed') and n->>'id' = any(%s)",
        (patient_id, ids),
    )
    clinicians: dict[str, list[str]] = {}
    for r in cur.fetchall():
        clinicians.setdefault(r["note_id"], []).append(r["name"])
    out = {}
    for n in notes:
        labels = [{"kind": "family", "name": f} for f in family] if n.get("shared_with_family") else []
        labels += [{"kind": "clinician", "name": c} for c in clinicians.get(str(n["id"]), [])]
        out[n["id"]] = labels
    return out


def decorate(cur: Cursor, patient_id, notes: list[dict], owner: bool) -> list[dict]:
    """Add shared_with (owner only) and the readings found in each note."""
    from ..vitals.store import readings_for_notes

    labels = share_labels(cur, patient_id, notes) if owner else {}
    vitals = readings_for_notes(cur, [n["id"] for n in notes])
    return [n | {"shared_with": labels.get(n["id"], []), "vitals": vitals.get(n["id"], [])} for n in notes]
