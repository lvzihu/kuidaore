from __future__ import annotations

import time

from core.booking_store import (
    load_booking_run,
    record_cancellation_outcome,
)
from core.local_chrome_form import LocalChromePage


def cancel_confirmed_booking(
    trip_id: str,
    place_id: str,
    page: LocalChromePage | None = None,
) -> dict:
    run = load_booking_run(trip_id)
    task = next((item for item in run.tasks if item.place_id == place_id), None)
    if task is None or task.status != "booked":
        raise ValueError("Cancellation requires a confirmed booked task.")
    if not task.management_url:
        raise ValueError("No online booking-management URL was captured; cancel with the provider directly.")

    active_page = page or LocalChromePage()
    active_page.navigate(task.management_url)
    first = active_page.evaluate(
        r"""
(() => {
  const visible = (el) => Boolean(el && el.offsetParent !== null && !el.disabled);
  const controls = Array.from(document.querySelectorAll('button, a, input[type="submit"]')).filter(visible);
  const control = controls.find((el) => /cancel (this )?(reservation|booking)|予約をキャンセル|予約キャンセル/i.test((el.innerText || el.value || '').trim()));
  if (!control) return false;
  control.click();
  return true;
})()
"""
    )
    if not first:
        raise RuntimeError("No unambiguous cancellation control was found.")
    time.sleep(1)
    confirmed_click = active_page.evaluate(
        r"""
(() => {
  const visible = (el) => Boolean(el && el.offsetParent !== null && !el.disabled);
  const controls = Array.from(document.querySelectorAll('button, input[type="submit"]')).filter(visible);
  const control = controls.find((el) => /confirm cancellation|cancel (reservation|booking)|キャンセルを確定|予約をキャンセルする/i.test((el.innerText || el.value || '').trim()));
  if (!control) return false;
  control.click();
  return true;
})()
"""
    )
    if not confirmed_click:
        raise RuntimeError("Cancellation confirmation control was not found after review.")

    deadline = time.monotonic() + 25
    evidence = None
    while time.monotonic() < deadline:
        time.sleep(0.5)
        state = active_page.evaluate(
            r"""
(() => {
  const text = document.body.innerText || '';
  const canceled = /reservation (was |is )?canceled|cancellation (is )?complete|予約.*キャンセル.*完了|キャンセルしました/i.test(text);
  const reference = text.match(/(?:cancellation|cancel|キャンセル)(?: number| no\.?|番号|ID)?\s*[:：#]?\s*([A-Z0-9-]{5,})/i);
  return {canceled, reference: reference ? reference[1] : null, url: location.href};
})()
"""
        )
        if state.get("canceled"):
            evidence = state.get("reference") or state.get("url")
            break
    if not evidence:
        raise RuntimeError("Cancellation was attempted but confirmation evidence was not detected.")

    record_cancellation_outcome(
        trip_id,
        place_id,
        cancellation_reference=evidence,
        note="Cancellation confirmation detected after explicit user-authorized cancellation.",
    )
    return {"place_id": place_id, "status": "canceled", "cancellation_reference": evidence}
