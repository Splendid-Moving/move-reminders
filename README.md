# Move Reminders

**What it does:** Every day at 11 AM, this automation checks the Splendid Moving Google Calendar for upcoming jobs and sends a personalized SMS reminder to each customer. Three batches go out — one for jobs happening in 7 days, one for 3 days out, and one for tomorrow.

**Why it exists:** To reduce no-shows, keep customers informed, and save the team from having to manually text every customer before their move.

**Trigger:** Daily at 11:00 AM (scheduled via Railway cron or APScheduler)

---

## Workflow Flow

```
Trigger (daily 11 AM)
        ↓
Fetch Upcoming Jobs
(Google Calendar — pulls events for tomorrow, +3 days, +7 days)
        ↓
Validate Jobs
(skip any calendar event that doesn't have Customer, Phone, and Date fields)
        ↓
Find GoHighLevel Contacts
(search CRM by phone number → fallback to name)
        ↓
Send SMS Reminders
(3 different message variants based on how many days out)
```

---

## Nodes Explained

### nodes/fetch_calendar_jobs.py

**What it does:**
Connects to Google Calendar using the service account and fetches all events on three target dates: tomorrow, 3 days from now, and 7 days from now.

**Job validation:**
Not every calendar event is a job — there may be internal reminders, blocks, or meetings. This node filters those out by checking the event description for three required fields:
- `Customer:` — the customer's full name
- `Phone:` — their phone number
- `Date:` or `Move date:` — the date of the move

If any of these are missing, the event is silently skipped with a log message.

**What it parses from each event:**
The event description is structured with `Key: Value` lines. The node parses all of them and pulls out:
- `name` — from the event title (calendar summary)
- `move_date` — formatted as MM/DD/YYYY
- `start_time` / `end_time` — the event's start/end times (used to build the arrival window)
- `phone`, `from_address`, `to_address`, `rate`, `movers`, `deposit`, `notes`

**Output:** A dict with three keys — `tomorrow`, `in_3_days`, `in_7_days` — each containing a list of job dicts.

---

### nodes/find_ghl_contacts.py

**What it does:**
For each job from the calendar, searches GoHighLevel CRM to find the matching contact. It enriches each job dict with the GHL contact details so the next node can send the message.

**Search strategy:**
1. **Phone first** — strips all non-digit characters from the calendar phone number and searches GHL. This is the most reliable match because phone numbers are unique.
2. **Name fallback** — if no phone match is found, searches by the customer's full name (the event title). This is less reliable since names can have slight variations, so always prefer having a clean phone number in the calendar.

**What gets added to each job dict:**
- `ghl_found` — True/False, whether a contact was found
- `ghl_contact_id` — the GHL contact ID (needed to send the SMS)
- `ghl_contact_name` — the name as it appears in GHL
- `ghl_contact_phone` — the phone as it appears in GHL
- `ghl_search_method` — `"phone"` or `"name"`, so you can see how it was matched
- `ghl_contact` — the full GHL contact object (passed forward but not printed)

**Output:** Same dict structure as input, with every job enriched with the above fields.

---

### nodes/send_reminders.py

**What it does:**
Builds and sends (or previews, in dry-run mode) a personalized SMS for each job where a GHL contact was found. Jobs with no GHL match are skipped and logged.

**Message templates:**
There are three distinct message templates at the top of the file — easy to find and edit:

- `MSG_7_DAYS` — friendly, low-urgency ("your move is coming up in 7 days")
- `MSG_3_DAYS` — a bit more nudging ("coming up in 3 days")
- `MSG_TOMORROW` — final reminder tone ("your move is TOMORROW")

Each message includes:
- Customer's first name (capitalized)
- The full formatted date: e.g. `Friday, March 28th`
- The arrival window: e.g. `8:00 AM – 9:00 AM` or `2:00 PM – 4:00 PM` (pulled from the calendar event's start and end times)
- The number of movers: e.g. `3 movers are scheduled to arrive between...`

**Example message (3-day reminder):**
```
Hi Antoinette! 👋 This is an automated reminder from Splendid Moving.

Your move is coming up in 3 days — Thursday, March 26th. 3 movers are scheduled to arrive between 9:00 AM – 10:00 AM.

Feel free to reply or give us a call if you have any questions — we're happy to help!

See you Thursday! 🚚
```

**Dry-run vs live:**
- `dry_run=True` (default) — prints each message to the console, does NOT send anything. Use this to verify everything looks right before going live.
- `dry_run=False` — actually calls the GHL conversations API to send the SMS.

**Output:** A list of result dicts — one per job — with `sent`, `skipped`, or `error` status.

---

## How the Arrival Window Works

Google Calendar event times represent the **arrival window** — for example, an event from 9:00 AM to 10:00 AM means movers will arrive *somewhere between* 9 and 10 AM. The code reads both `start.dateTime` and `end.dateTime` from the event and formats them as `9:00 AM – 10:00 AM`. This is what gets included in the message.

If for some reason the event has no time (all-day event), the message falls back to `"your scheduled arrival window"`.

---

## Calendar Event Format

Each job event in Google Calendar must follow this description structure:

```
Customer: Antoinette Gill
Phone: +1(310)703-8656
Date: 03/26/2026
From: 1501 Artesia Blvd, Manhattan Beach, CA 90266
To: 2009 Marshallfield Ln, Redondo Beach, CA 90278
Distance: 1.0 miles
Rate: $135 cash /$145 card
Movers: 3
Deposit: 50
Source:
Notes:
a prior call, wrapping materials, boxes. both locations are townhouses.
```

- The event **title** (calendar summary) is used as the customer name.
- The description is parsed line by line. `Notes:` can span multiple lines.
- Events missing `Customer:`, `Phone:`, or `Date:`/`Move date:` are automatically skipped.

---

## Setup & Run

### 1. Install dependencies
```bash
cd move_reminders
pip install -r requirements.txt
```

### 2. Configure environment variables

Copy `.env.example` to `.env`:
```bash
cp .env.example .env
```

Fill in the following:

| Variable | What it is |
|----------|-----------|
| `CALENDAR_ID` | Google Calendar ID — usually `info@splendidmoving.com` |
| `SERVICE_ACCOUNT_B64` | Base64-encoded service account JSON (see below) |
| `GHL_ACCESS_TOKEN` | GoHighLevel API access token |
| `GHL_LOCATION_ID` | GoHighLevel location ID |

### 3. Dry run (recommended first step)

Fetches all upcoming jobs, looks them up in GHL, and prints what messages *would* be sent — without sending anything:
```bash
python main.py
```

### 4. Live run (actually sends SMS)

```bash
python main.py --send
```

---

## Deploying to Railway

### Generating the Base64 service account

On your Mac, run:
```bash
base64 -i service_account.json | tr -d '\n'
```
Copy the output and set it as the `SERVICE_ACCOUNT_B64` environment variable in Railway.

### Credential lookup order

The code checks for credentials in this order:
1. `SERVICE_ACCOUNT_B64` — base64-encoded JSON string (preferred for Railway)
2. `SERVICE_ACCOUNT_JSON` — raw JSON string (fallback)
3. `service_account.json` file in the project folder (local dev only)

### Railway environment variables to set

```
CALENDAR_ID=info@splendidmoving.com
SERVICE_ACCOUNT_B64=<paste your base64 string>
GHL_ACCESS_TOKEN=<your token>
GHL_LOCATION_ID=<your location id>
```

### Scheduling (11 AM daily)

In Railway, set a cron job with the schedule:
```
0 11 * * *
```
And the start command:
```
python main.py --send
```

---

## Debugging

**Test a single node (run from the `move_reminders/` folder):**

```bash
# Check that the calendar fetch + job validation is working
python nodes/fetch_calendar_jobs.py

# Check that GHL contact lookup is working (runs calendar fetch first)
python nodes/find_ghl_contacts.py

# Preview all messages that would be sent (runs full pipeline, dry run)
python nodes/send_reminders.py
```

**Check logs:** `automation.log` in this folder is updated every run. Also check Telegram if you've configured the error bot.

**Common issues:**

| Problem | Likely cause | Fix |
|---------|-------------|-----|
| `No service account credentials found` | Missing credentials | Set `SERVICE_ACCOUNT_B64` in `.env` or Railway |
| `Failed to decode SERVICE_ACCOUNT_B64` | Bad base64 string | Re-run `base64 -i service_account.json \| tr -d '\n'` |
| `GHL contact NOT FOUND` | Customer not in CRM, or phone format mismatch | Check the phone number in the calendar matches what's in GHL |
| `GHL API error 401` | Expired or wrong access token | Refresh `GHL_ACCESS_TOKEN` in `.env` or Railway |
| All events skipped | Calendar events missing required fields | Make sure each job has `Customer:`, `Phone:`, and `Date:` in the description |
