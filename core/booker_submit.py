from __future__ import annotations

import time

from core.booking_store import load_booking_run, record_booking_outcome
from core.local_chrome_form import LocalChromePage
from core.provider_policy import manual_only_reason


def submit_staged_booking(
    trip_id: str,
    place_id: str,
    page: LocalChromePage | None = None,
) -> dict:
    run = load_booking_run(trip_id)
    if run.status != "in_progress" or not run.authorized_at:
        raise ValueError("Submission requires persisted GO_BOOK authorization.")
    task = next((item for item in run.tasks if item.place_id == place_id), None)
    if task is None or task.status != "ready" or not task.form_staged:
        raise ValueError("Submission requires a successfully staged ready task.")
    if reason := manual_only_reason(task.staging_url or task.reservation_url):
        raise ValueError(reason)

    active_page = page or LocalChromePage()
    preflight = active_page.evaluate(
        """
(() => {
  const visible = (el) => Boolean(el && el.offsetParent !== null && !el.disabled);
  const terms = Array.from(document.querySelectorAll('input[type="checkbox"]'))
    .find((el) => /agree|term|consent|同意/i.test([
      el.name, el.id, el.getAttribute('aria-label'),
      el.labels && el.labels[0] ? el.labels[0].textContent : ''
    ].filter(Boolean).join(' ')));
  if (terms && !terms.checked) {
    terms.checked = true;
    terms.dispatchEvent(new Event('change', {bubbles: true}));
  }
  const candidates = Array.from(document.querySelectorAll(
    'button[type="submit"], input[type="submit"], button.js-booking-submit[type="button"]'
  )).filter(visible);
  const submit = candidates.find((el) => {
    const text = (el.innerText || el.value || '').trim();
    return /make a reservation|reserve|book|予約する|予約を確定|確定/i.test(text) &&
      !/login|sign in|back|cancel|戻る|キャンセル/i.test(text);
  });
  return {
    ready: Boolean(submit),
    submit_label: submit ? (submit.innerText || submit.value || '').trim() : null,
    terms_checked: terms ? terms.checked : null
  };
})()
"""
    )
    if not preflight.get("ready"):
        raise RuntimeError("No unambiguous final reservation submit control was found.")

    clicked = active_page.evaluate(
        """
(() => {
  const visible = (el) => Boolean(el && el.offsetParent !== null && !el.disabled);
  const candidates = Array.from(document.querySelectorAll(
    'button[type="submit"], input[type="submit"], button.js-booking-submit[type="button"]'
  )).filter(visible);
  const submit = candidates.find((el) => {
    const text = (el.innerText || el.value || '').trim();
    return /make a reservation|reserve|book|予約する|予約を確定|確定/i.test(text) &&
      !/login|sign in|back|cancel|戻る|キャンセル/i.test(text);
  });
  if (!submit) return false;
  submit.click();
  return true;
})()
"""
    )
    if not clicked:
        raise RuntimeError("Final reservation control disappeared before submission.")

    confirmation = None
    management_url = None
    deadline = time.monotonic() + 25
    while time.monotonic() < deadline:
        time.sleep(0.5)
        state = active_page.evaluate(
            r"""
(() => {
  const text = document.body.innerText || '';
  const confirmed = /reservation (is )?(complete|confirmed)|booking (is )?confirmed|予約(が)?完了|予約を受け付けました/i.test(text);
  const reference = text.match(/(?:confirmation|reservation|booking|予約)(?: number| no\.?|番号|ID)?\s*[:：#]?\s*([A-Z0-9-]{5,})/i);
  return {confirmed, reference: reference ? reference[1] : null, url: location.href};
})()
"""
        )
        if state.get("confirmed"):
            confirmation = state.get("reference") or state.get("url")
            management_url = state.get("url")
            break
    if not confirmation:
        record_booking_outcome(
            trip_id,
            place_id,
            "needs_user",
            note="Submission was clicked but an unambiguous confirmation was not detected.",
        )
        return {
            "place_id": place_id,
            "status": "needs_user",
            "submitted": True,
            "confirmation_reference": None,
        }

    record_booking_outcome(
        trip_id,
        place_id,
        "booked",
        confirmation_reference=confirmation,
        management_url=management_url,
        note="Reservation confirmation detected after authorized submission.",
    )
    return {
        "place_id": place_id,
        "status": "booked",
        "submitted": True,
        "confirmation_reference": confirmation,
    }
