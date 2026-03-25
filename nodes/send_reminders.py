"""
NODE: Send SMS Reminders via GoHighLevel
PURPOSE: Sends a personalized SMS reminder to each customer based on how many days until their move.
         7-day, 3-day, and 1-day (tomorrow) messages each have a distinct tone and content.
INPUT:  Dict with 'tomorrow', 'in_3_days', 'in_7_days' — jobs enriched with ghl_contact data
OUTPUT: List of result dicts — one per job — with 'sent', 'skipped', or 'error' status
DEPENDENCIES: requests, python-dotenv
"""

import os
import requests
from datetime import datetime
from dotenv import load_dotenv

load_dotenv()

GHL_ACCESS_TOKEN = os.getenv("GHL_ACCESS_TOKEN")
BASE_URL = "https://services.leadconnectorhq.com"

# ============================================
# MESSAGE TEMPLATES (Easy to find and edit)
# ============================================

MSG_7_DAYS = """Hi {first_name}! 👋 This is an automated reminder from Splendid Moving.

Your move is coming up in 7 days — {move_date_formatted}. {movers_label} are scheduled to arrive between {arrival_window}.

Feel free to reply or give us a call if you have any questions — we're looking forward to helping you move!

See you {day_name}! 🚚"""

MSG_3_DAYS = """Hi {first_name}! 👋 This is an automated reminder from Splendid Moving.

Your move is coming up in 3 days — {move_date_formatted}. {movers_label} are scheduled to arrive between {arrival_window}.

Feel free to reply or give us a call if you have any questions — we're happy to help!

See you {day_name}! 🚚"""

MSG_TOMORROW = """Hi {first_name}! 👋 This is an automated reminder from Splendid Moving.

Your move is TOMORROW — {move_date_formatted}. {movers_label} are scheduled to arrive between {arrival_window}.

We can't wait to help you move! 📦

See you tomorrow! 🚚"""


TEMPLATES = {
    "in_7_days":  MSG_7_DAYS,
    "in_3_days":  MSG_3_DAYS,
    "tomorrow":   MSG_TOMORROW,
}

# ============================================


def _get_headers():
    return {
        "Authorization": f"Bearer {GHL_ACCESS_TOKEN}",
        "Version": "2021-07-28",
        "Content-Type": "application/json",
        "Accept": "application/json",
    }


def _fmt_dt(iso: str) -> str:
    """Converts an ISO datetime string to a short time label like '9:00 AM'."""
    from datetime import datetime
    from zoneinfo import ZoneInfo
    dt = datetime.fromisoformat(iso).astimezone(ZoneInfo("America/Los_Angeles"))
    return dt.strftime("%-I:%M %p")


def _format_arrival_window(start_time: str, end_time: str) -> str:
    """
    Returns the arrival window string, e.g. '8:00 AM – 9:00 AM' or '2:00 PM – 4:00 PM'.
    Falls back gracefully if times are missing or can't be parsed.
    """
    if not start_time or "T" not in start_time:
        return "your scheduled arrival window"
    try:
        start_label = _fmt_dt(start_time)
        if end_time and "T" in end_time:
            end_label = _fmt_dt(end_time)
            return f"{start_label} – {end_label}"
        return start_label
    except Exception:
        return "your scheduled arrival window"


def _get_first_name(full_name: str) -> str:
    """Returns the capitalized first name from a full name string."""
    if not full_name:
        return "there"
    return full_name.strip().split()[0].capitalize()


def _ordinal(n: int) -> str:
    """Returns the ordinal suffix for a day number, e.g. 1 → '1st', 28 → '28th'."""
    if 11 <= (n % 100) <= 13:
        return f"{n}th"
    return f"{n}{['th', 'st', 'nd', 'rd', 'th'][min(n % 10, 4)]}"


def _movers_label(movers_str: str) -> str:
    """Returns a label like '3 movers' or 'Your movers' if the count is missing."""
    try:
        count = int(str(movers_str).strip())
        return f"{count} mover{'s' if count != 1 else ''}"
    except (ValueError, TypeError):
        return "Your movers"


def _format_move_date(move_date_str: str) -> tuple[str, str]:
    """
    Parses a move_date string (MM/DD/YYYY) and returns:
      - move_date_formatted: e.g. 'Friday, March 28th'
      - day_name: e.g. 'Friday'
    """
    try:
        dt = datetime.strptime(move_date_str, "%m/%d/%Y")
        day_name = dt.strftime("%A")                    # e.g. Friday
        month    = dt.strftime("%B")                    # e.g. March
        day_ord  = _ordinal(dt.day)                     # e.g. 28th
        return f"{day_name}, {month} {day_ord}", day_name
    except Exception:
        return move_date_str, ""


def _send_sms(contact_id: str, message: str) -> dict:
    """Sends an SMS via GoHighLevel conversations API."""
    url = f"{BASE_URL}/conversations/messages"
    payload = {
        "contactId": contact_id,
        "type": "SMS",
        "message": message,
    }
    response = requests.post(url, headers=_get_headers(), json=payload)
    if response.status_code not in [200, 201]:
        raise Exception(f"GHL API error {response.status_code}: {response.text}")
    return response.json()


def execute(jobs_by_day: dict, dry_run: bool = True) -> list:
    """
    Sends (or previews) SMS reminders for all jobs.
    dry_run=True  → prints messages but does NOT send
    dry_run=False → actually sends via GHL API
    Returns a list of result dicts.
    """
    results = []

    for day_key, jobs in jobs_by_day.items():
        template = TEMPLATES[day_key]

        for job in jobs:
            result = {
                "day": day_key,
                "calendar_name": job["name"],
                "move_date": job["move_date"],
                "ghl_found": job["ghl_found"],
                "ghl_contact_id": job["ghl_contact_id"],
                "sent": False,
                "skipped": False,
                "error": None,
                "message_preview": None,
            }

            if not job["ghl_found"] or not job["ghl_contact_id"]:
                result["skipped"] = True
                result["skip_reason"] = "GHL contact not found"
                results.append(result)
                continue

            # Build the message
            first_name = _get_first_name(job.get("ghl_contact_name") or job["name"])
            arrival_window = _format_arrival_window(job.get("start_time", ""), job.get("end_time", ""))
            move_date_formatted, day_name = _format_move_date(job["move_date"])
            movers = _movers_label(job.get("movers", ""))
            message = template.format(
                first_name=first_name,
                move_date_formatted=move_date_formatted,
                day_name=day_name,
                arrival_window=arrival_window,
                movers_label=movers,
            )
            result["message_preview"] = message

            if dry_run:
                result["skipped"] = True
                result["skip_reason"] = "dry_run mode"
                print(f"\n  [DRY RUN] Would send to {job['name']} ({day_key}):")
                print(f"  To: {job['ghl_contact_phone']} | Contact ID: {job['ghl_contact_id']}")
                print(f"  Message:\n{message}")
            else:
                try:
                    _send_sms(job["ghl_contact_id"], message)
                    result["sent"] = True
                    print(f"  [SENT] {job['name']} ({day_key})")
                except Exception as e:
                    result["error"] = str(e)
                    print(f"  [ERROR] {job['name']} ({day_key}): {e}")

            results.append(result)

    return results


if __name__ == "__main__":
    # Standalone test — runs full pipeline in dry_run mode
    import sys
    sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
    from nodes.fetch_calendar_jobs import execute as fetch_jobs
    from nodes.find_ghl_contacts import execute as find_contacts
    jobs = fetch_jobs()
    jobs = find_contacts(jobs)
    execute(jobs, dry_run=True)
