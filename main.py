"""
MAIN WORKFLOW ORCHESTRATOR
Move Reminders — runs daily at 11 AM, sends SMS reminders to customers with upcoming moves.

Dry-run mode (default): fetches calendar jobs + GHL contacts, prints a report — does NOT send.
Live mode: python main.py --send
"""

import argparse
from utils.logger import log_info, log_error
from nodes import fetch_calendar_jobs, find_ghl_contacts, send_reminders


def run_workflow(dry_run: bool = True):
    mode_label = "DRY RUN" if dry_run else "LIVE"
    log_info(f"=== Move Reminders Workflow Starting ({mode_label}) ===")

    # Step 1: Fetch upcoming jobs from Google Calendar
    log_info("Step 1: Fetching upcoming jobs from Google Calendar...")
    try:
        jobs_by_day = fetch_calendar_jobs.execute()
    except Exception as e:
        log_error(f"Failed to fetch calendar jobs: {e}")
        return

    total_jobs = sum(len(v) for v in jobs_by_day.values())
    if total_jobs == 0:
        log_info("No upcoming jobs found for tomorrow, 3 days, or 7 days. Nothing to do.")
        return

    # Step 2: Find each customer in GoHighLevel
    log_info("Step 2: Looking up customers in GoHighLevel CRM...")
    try:
        jobs_by_day = find_ghl_contacts.execute(jobs_by_day)
    except Exception as e:
        log_error(f"Failed to look up GHL contacts: {e}")
        return

    # Step 3: Send (or preview) SMS reminders
    log_info(f"Step 3: {'Previewing' if dry_run else 'Sending'} SMS reminders...")
    try:
        results = send_reminders.execute(jobs_by_day, dry_run=dry_run)
    except Exception as e:
        log_error(f"Failed during send_reminders: {e}")
        return

    # Summary report
    sent    = sum(1 for r in results if r["sent"])
    skipped = sum(1 for r in results if r["skipped"])
    errors  = sum(1 for r in results if r["error"])

    log_info("=== Workflow Complete ===")
    log_info(f"  Total jobs:  {total_jobs}")
    log_info(f"  Sent:        {sent}")
    log_info(f"  Skipped:     {skipped}  (dry_run or contact not found)")
    log_info(f"  Errors:      {errors}")

    if errors > 0:
        failed = [r for r in results if r["error"]]
        for r in failed:
            log_error(f"  Failed: {r['calendar_name']} ({r['day']}) — {r['error']}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Move Reminders — SMS workflow")
    parser.add_argument(
        "--send",
        action="store_true",
        help="Actually send SMS messages. Without this flag, runs in dry-run mode."
    )
    args = parser.parse_args()
    run_workflow(dry_run=not args.send)
