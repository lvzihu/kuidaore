from __future__ import annotations

from urllib.parse import parse_qs, urlencode, urlparse

from core.booking_profile_store import load_trip_booking_profile
from core.booking_store import load_booking_run, save_booking_run
from core.local_chrome_form import LocalChromePage, fill_contact_and_cheapest_course
from core.provider_policy import manual_only_reason


def _staging_url(task) -> str | None:
    if task.staging_url:
        return task.staging_url
    if not task.reservation_url:
        return None
    parsed = urlparse(task.reservation_url)
    query = parse_qs(parsed.query)
    rcd = query.get("rcd", [None])[0]
    if parsed.hostname == "yoyaku.tabelog.com" and rcd:
        params = urlencode(
            {
                "member": task.party_size,
                "rcd": rcd,
                "visit_date": task.date.strftime("%Y%m%d"),
                "visit_time": task.start_time.strftime("%H%M"),
            }
        )
        return f"https://yoyaku.tabelog.com/yoyaku/net_booking_form/new?{params}"
    return None


def stage_booking_form(trip_id: str, place_id: str, page: LocalChromePage | None = None) -> dict:
    run = load_booking_run(trip_id)
    if run.status not in {"discovered", "in_progress", "needs_user"}:
        raise ValueError("Form staging requires discovery or an authorized retry state.")
    task = next((item for item in run.tasks if item.place_id == place_id), None)
    if task is None or task.status not in {"ready", "needs_user"}:
        raise ValueError("Form staging requires an online-ready booking task.")
    if task.availability != "available":
        raise ValueError("Confirm availability before staging the booking form.")
    staging_url = _staging_url(task)
    if not staging_url:
        raise ValueError("Re-run booking inspection to capture the exact detail-form URL.")
    if reason := manual_only_reason(staging_url):
        raise ValueError(reason)
    profile = load_trip_booking_profile(trip_id)
    if not profile.complete:
        raise ValueError("Complete the trip booking-contact profile before form staging.")

    active_page = page or LocalChromePage()
    active_page.navigate(staging_url)
    result = fill_contact_and_cheapest_course(profile, active_page)
    if result.missing:
        raise RuntimeError(f"Reservation form fields were not populated: {result.missing}")
    selected_course = result.cheapest_course

    staged_task = task.model_copy(
        update={
            "status": "ready",
            "selected_course_name": (selected_course or {}).get("name") or task.selected_course_name,
            "selected_course_price_per_person": (selected_course or {}).get("price_per_person") or task.selected_course_price_per_person,
            "form_staged": True,
        }
    )
    save_booking_run(
        run.model_copy(
            update={
                "status": "in_progress" if run.authorized_at else "discovered",
                "tasks": [
                    staged_task if item.place_id == place_id else item
                    for item in run.tasks
                ]
            }
        )
    )
    return {
        "place_id": place_id,
        "date": task.date.isoformat(),
        "time": task.start_time.isoformat(),
        "party_size": task.party_size,
        "contact_fields_populated": not result.missing,
        "selected_course": selected_course or (
            {"name": task.selected_course_name, "price_per_person": task.selected_course_price_per_person}
            if task.selected_course_name else None
        ),
        "submitted": False,
    }
