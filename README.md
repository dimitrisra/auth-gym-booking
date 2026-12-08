# AUTH Gym Booking Automation

Automatically books the **Fitness Center** at the [Aristotle University of Thessaloniki gym portal](https://gym.auth.gr/reservations/) for every workday of the next week. Optionally sends a Telegram notification on each successful booking.

## How it works

1. Logs in using your institutional (ΑΠΘ) credentials (and stops with a clear error if the login fails)
2. Navigates to the Court Reservations section
3. For each weekday (Mon–Fri) of the upcoming week, selects the Fitness Center, picks the first available slot from a prioritised list, and confirms the booking
4. Sends a Telegram message for each booking, plus one listing any day it could not book

## Prerequisites

- Python 3.10+
- Google Chrome (or another Chromium browser such as Brave — set `BROWSER_PATH` in `.env`)

No separate ChromeDriver download is needed: Selenium 4.11+ fetches the right one automatically.

## Installation

```bash
pip install -r requirements.txt
```

## Configuration

Copy `.env.example` to `.env` and fill in your details:

```env
AUTH_USERNAME=your_auth_username
AUTH_PASSWORD=your_auth_password

# Optional — remove if you don't want Telegram notifications
TELEGRAM_BOT_TOKEN=your_bot_token
TELEGRAM_CHAT_ID=your_chat_id
```

> **Never commit `.env` to version control.** It is already listed in `.gitignore`.

## Usage

```bash
python gym_booking.py                      # book Mon–Fri of next week
python gym_booking.py --dry-run            # go through every step, but don't press "Book Now"
python gym_booking.py --days mon,wed,fri   # only some days
python gym_booking.py --times 17:30,18:30  # your own time preference, in order
python gym_booking.py --headless           # no browser window (for scheduled runs)
```

Without `--headless` the browser window stays open afterwards so you can check the bookings.
Try `--dry-run` first after any change on the portal.

The script exits with code `0` if at least one day was booked, `1` if none, and `2` if `.env` is missing credentials — handy for schedulers.

### Running it automatically every week

- **Windows (Task Scheduler):** create a weekly task (e.g. when booking for next week opens) with
  program `python` and arguments `C:\path\to\gym_booking.py --headless`.
- **macOS / Linux (cron):** `0 9 * * 5 cd /path/to/repo && python3 gym_booking.py --headless`

## Preferred time slots

The script tries the following slots in order, picking the first available one per day:

```
12:00 → 14:30 → 15:30 → 16:30 → 17:30 → 18:30
```

Pass `--times` to change them for one run, or edit the `PREFERRED_TIMES` list in `gym_booking.py` to change the default.

## Fair use

Book only the slots you will actually use, and cancel the ones you won't, so other students can have them.
This project is not affiliated with the Aristotle University of Thessaloniki.
