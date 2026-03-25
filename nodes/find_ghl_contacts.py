"""
NODE: Find GoHighLevel Contacts
PURPOSE: For each job from the calendar, searches GoHighLevel CRM to find the matching contact.
         Tries phone number first (most reliable), falls back to customer name.
INPUT:  Dict with keys 'tomorrow', 'in_3_days', 'in_7_days' — lists of job dicts
OUTPUT: Same structure, each job enriched with 'ghl_contact_id', 'ghl_contact', 'ghl_found' fields
DEPENDENCIES: requests, python-dotenv
"""

import os
import re
import requests
from dotenv import load_dotenv

load_dotenv()

GHL_ACCESS_TOKEN = os.getenv("GHL_ACCESS_TOKEN")
GHL_LOCATION_ID = os.getenv("GHL_LOCATION_ID")
BASE_URL = "https://services.leadconnectorhq.com"

def _get_headers():
    return {
        "Authorization": f"Bearer {GHL_ACCESS_TOKEN}",
        "Version": "2021-07-28",
        "Content-Type": "application/json",
        "Accept": "application/json",
    }


def _normalize_phone(phone: str) -> str:
    """Strips all non-digit characters from a phone number."""
    return re.sub(r"\D", "", phone)


def _search_contact_by_phone(phone: str) -> dict | None:
    """Searches GHL for a contact by phone number."""
    normalized = _normalize_phone(phone)
    if not normalized:
        return None

    url = f"{BASE_URL}/contacts/"
    params = {
        "locationId": GHL_LOCATION_ID,
        "query": normalized,
    }
    response = requests.get(url, headers=_get_headers(), params=params)
    if response.status_code == 200:
        contacts = response.json().get("contacts", [])
        if contacts:
            return contacts[0]
    return None


def _search_contact_by_name(name: str) -> dict | None:
    """Searches GHL for a contact by full name."""
    if not name:
        return None

    url = f"{BASE_URL}/contacts/"
    params = {
        "locationId": GHL_LOCATION_ID,
        "query": name,
    }
    response = requests.get(url, headers=_get_headers(), params=params)
    if response.status_code == 200:
        contacts = response.json().get("contacts", [])
        if contacts:
            return contacts[0]
    return None


def _enrich_job(job: dict) -> dict:
    """Tries to find the GHL contact for a job. Enriches job dict in place."""
    contact = None
    search_method = None

    # 1. Try by phone (most reliable)
    if job.get("phone"):
        contact = _search_contact_by_phone(job["phone"])
        if contact:
            search_method = "phone"

    # 2. Fall back to name
    if not contact and job.get("name"):
        contact = _search_contact_by_name(job["name"])
        if contact:
            search_method = "name"

    job["ghl_found"] = contact is not None
    job["ghl_search_method"] = search_method
    job["ghl_contact_id"] = contact.get("id") if contact else None
    job["ghl_contact_name"] = (
        f"{contact.get('firstName', '')} {contact.get('lastName', '')}".strip()
        if contact else None
    )
    job["ghl_contact_phone"] = contact.get("phone") if contact else None
    job["ghl_contact"] = contact  # Full contact object (for send_reminders node)

    return job


def execute(jobs_by_day: dict) -> dict:
    """
    Enriches each job with GHL contact data.
    Input/output: dict with 'tomorrow', 'in_3_days', 'in_7_days' keys.
    """
    for day_key, jobs in jobs_by_day.items():
        for job in jobs:
            _enrich_job(job)

    # Print summary
    for day_key, jobs in jobs_by_day.items():
        found = sum(1 for j in jobs if j["ghl_found"])
        print(f"  {day_key}: {found}/{len(jobs)} contacts found in GHL")
        for job in jobs:
            status = "FOUND" if job["ghl_found"] else "NOT FOUND"
            method = f" (via {job['ghl_search_method']})" if job["ghl_search_method"] else ""
            print(f"    [{status}]{method} {job['name']} | Calendar phone: {job['phone']} | GHL: {job['ghl_contact_name']} {job['ghl_contact_phone']}")

    return jobs_by_day


if __name__ == "__main__":
    # Standalone test — runs fetch first
    import sys
    sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
    from nodes.fetch_calendar_jobs import execute as fetch_jobs
    jobs = fetch_jobs()
    result = execute(jobs)
    import json
    # Print without the full ghl_contact object to keep output clean
    for day, day_jobs in result.items():
        print(f"\n--- {day} ---")
        for j in day_jobs:
            j_clean = {k: v for k, v in j.items() if k != "ghl_contact"}
            print(json.dumps(j_clean, indent=2))
