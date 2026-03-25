"""
NODE: Fetch Upcoming Jobs from Google Calendar
PURPOSE: Queries Google Calendar for jobs happening exactly 1, 3, or 7 days from today.
         Each calendar event has the customer name as the title and job details in the description.
INPUT:  None (reads from Google Calendar using service account)
OUTPUT: Dict with keys 'tomorrow', 'in_3_days', 'in_7_days' — each a list of job dicts
DEPENDENCIES: google-auth, google-api-python-client, python-dotenv
"""

import os
import json
import base64
import re
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo
from dotenv import load_dotenv
from google.oauth2 import service_account
from googleapiclient.discovery import build

load_dotenv()

CALENDAR_ID = os.getenv("CALENDAR_ID", "primary")
TIMEZONE = ZoneInfo("America/Los_Angeles")


def _load_service_account_creds() -> dict:
    """
    Loads the Google service account credentials. Lookup order:
      1. SERVICE_ACCOUNT_B64 env var  — base64-encoded JSON (preferred for Railway)
      2. SERVICE_ACCOUNT_JSON env var — raw JSON string (fallback)
      3. service_account.json file    — local development fallback
    """
    b64 = os.getenv("SERVICE_ACCOUNT_B64")
    if b64:
        try:
            return json.loads(base64.b64decode(b64).decode("utf-8"))
        except Exception as e:
            raise ValueError(f"Failed to decode SERVICE_ACCOUNT_B64: {e}")

    raw = os.getenv("SERVICE_ACCOUNT_JSON")
    if raw:
        try:
            return json.loads(raw)
        except Exception as e:
            raise ValueError(f"Failed to parse SERVICE_ACCOUNT_JSON: {e}")

    sa_path = os.path.normpath(os.path.join(os.path.dirname(__file__), "..", "service_account.json"))
    if os.path.exists(sa_path):
        with open(sa_path) as f:
            return json.load(f)

    raise FileNotFoundError(
        "No service account credentials found. Set SERVICE_ACCOUNT_B64 or SERVICE_ACCOUNT_JSON, "
        "or place service_account.json in the move_reminders folder."
    )


def _get_calendar_service():
    """Authenticates and returns the Google Calendar service."""
    creds_dict = _load_service_account_creds()
    creds = service_account.Credentials.from_service_account_info(
        creds_dict,
        scopes=["https://www.googleapis.com/auth/calendar.readonly"]
    )
    return build("calendar", "v3", credentials=creds)


def _parse_description(description: str) -> dict:
    """Parses the structured job description from a calendar event."""
    fields = {}
    if not description:
        return fields

    # Each field is on its own line in "Key: Value" format
    # Notes can span multiple lines so we handle them specially
    lines = description.strip().splitlines()
    current_key = None
    current_value_lines = []

    for line in lines:
        match = re.match(r"^([A-Za-z ]+):\s*(.*)", line)
        if match:
            # Save previous key
            if current_key:
                fields[current_key] = "\n".join(current_value_lines).strip()
            current_key = match.group(1).strip().lower().replace(" ", "_")
            current_value_lines = [match.group(2).strip()]
        else:
            # Continuation of multi-line value (e.g. Notes)
            if current_key:
                current_value_lines.append(line.strip())

    if current_key:
        fields[current_key] = "\n".join(current_value_lines).strip()

    return fields


def _is_valid_job(details: dict) -> bool:
    """
    Returns True only if the event description contains the three required fields:
      - customer
      - phone
      - date  OR  move_date
    This filters out non-job calendar events (e.g. reminders, meetings, blocks).
    """
    has_customer = bool(details.get("customer", "").strip())
    has_phone    = bool(details.get("phone", "").strip())
    has_date     = bool(details.get("date", "").strip() or details.get("move_date", "").strip())
    return has_customer and has_phone and has_date


def _fetch_jobs_on_date(service, target_date) -> list:
    """Fetches all calendar events on a specific date, filtered to valid jobs only."""
    # Build start/end of day in LA timezone, then convert to UTC for API
    day_start = datetime(target_date.year, target_date.month, target_date.day,
                         0, 0, 0, tzinfo=TIMEZONE)
    day_end = datetime(target_date.year, target_date.month, target_date.day,
                       23, 59, 59, tzinfo=TIMEZONE)

    events_result = service.events().list(
        calendarId=CALENDAR_ID,
        timeMin=day_start.isoformat(),
        timeMax=day_end.isoformat(),
        singleEvents=True,
        orderBy="startTime"
    ).execute()

    events = events_result.get("items", [])
    jobs = []

    for event in events:
        title = event.get("summary", "").strip()
        description = event.get("description", "")
        start = event.get("start", {})
        end   = event.get("end", {})
        start_time = start.get("dateTime") or start.get("date", "")
        end_time   = end.get("dateTime") or end.get("date", "")

        details = _parse_description(description)

        # Skip events that aren't jobs (missing required fields)
        if not _is_valid_job(details):
            print(f"    Skipping non-job event: '{title}'")
            continue

        job = {
            "name": title,
            "move_date": target_date.strftime("%m/%d/%Y"),
            "start_time": start_time,
            "end_time": end_time,
            "phone": details.get("phone", ""),
            "from_address": details.get("from", ""),
            "to_address": details.get("to", ""),
            "rate": details.get("rate", ""),
            "movers": details.get("movers", ""),
            "deposit": details.get("deposit", ""),
            "notes": details.get("notes", ""),
            "raw_description": description,
        }
        jobs.append(job)

    return jobs


def execute() -> dict:
    """
    Fetches jobs for tomorrow, 3 days from now, and 7 days from now.
    Returns a dict with keys: 'tomorrow', 'in_3_days', 'in_7_days'
    """
    service = _get_calendar_service()
    today = datetime.now(tz=TIMEZONE).date()

    tomorrow     = today + timedelta(days=1)
    in_3_days    = today + timedelta(days=3)
    in_7_days    = today + timedelta(days=7)

    result = {
        "tomorrow":  _fetch_jobs_on_date(service, tomorrow),
        "in_3_days": _fetch_jobs_on_date(service, in_3_days),
        "in_7_days": _fetch_jobs_on_date(service, in_7_days),
    }

    print(f"  Calendar fetch complete:")
    print(f"    Tomorrow ({tomorrow}):    {len(result['tomorrow'])} job(s)")
    print(f"    In 3 days ({in_3_days}): {len(result['in_3_days'])} job(s)")
    print(f"    In 7 days ({in_7_days}): {len(result['in_7_days'])} job(s)")

    return result


if __name__ == "__main__":
    # Standalone test
    jobs = execute()
    import json as _json
    print(_json.dumps(jobs, indent=2))
