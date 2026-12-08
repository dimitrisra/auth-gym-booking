import argparse
import os
import sys
import time
import logging
import datetime
import requests
from dotenv import load_dotenv
from selenium import webdriver
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC

# ==========================================
# Configuration
# ==========================================

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%H:%M:%S",
)
log = logging.getLogger(__name__)

load_dotenv(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env"))

USERNAME = os.getenv("AUTH_USERNAME")
PASSWORD = os.getenv("AUTH_PASSWORD")
TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")
TELEGRAM_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID")

BASE_URL = "https://gym.auth.gr/reservations/"
PREFERRED_TIMES = ["12:00", "14:30", "15:30", "16:30", "17:30", "18:30"]

# The portal's calendar uses English aria-labels ("March 3, 2026"). Spelled out
# here so the script works the same whatever the computer's language/locale is.
MONTHS_EN = ["January", "February", "March", "April", "May", "June", "July",
             "August", "September", "October", "November", "December"]
WEEKDAYS = ["mon", "tue", "wed", "thu", "fri"]


def date_label(d: datetime.date) -> str:
    return f"{MONTHS_EN[d.month - 1]} {d.day}, {d.year}"


def get_next_week_workdays(days: list[str] | None = None) -> list[datetime.date]:
    """Returns the chosen weekdays (default Monday–Friday) of the next calendar week."""
    today = datetime.date.today()
    days_until_monday = (7 - today.weekday()) % 7 or 7
    next_monday = today + datetime.timedelta(days=days_until_monday)
    wanted = days or WEEKDAYS
    return [next_monday + datetime.timedelta(days=WEEKDAYS.index(d)) for d in wanted]


# ==========================================
# Notifications
# ==========================================

def send_telegram_message(text: str) -> None:
    """Sends a notification to the configured Telegram chat."""
    if not TELEGRAM_BOT_TOKEN or not TELEGRAM_CHAT_ID:
        log.info("Telegram credentials not set — skipping notification.")
        return
    try:
        requests.post(
            f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage",
            json={"chat_id": TELEGRAM_CHAT_ID, "text": text},
            timeout=10,
        )
    except requests.RequestException as e:
        log.error("Failed to send Telegram message: %s", e)


# ==========================================
# Browser helpers
# ==========================================

def js_click(driver, element) -> None:
    """Scrolls an element into view and clicks it via JavaScript."""
    driver.execute_script("arguments[0].scrollIntoView({block: 'center'});", element)
    time.sleep(0.5)
    driver.execute_script("arguments[0].click();", element)


def wait_and_click(driver, by, locator, timeout: int = 10):
    """Waits for an element to be clickable and clicks it."""
    element = WebDriverWait(driver, timeout).until(
        EC.element_to_be_clickable((by, locator))
    )
    js_click(driver, element)
    return element


def build_driver(headless: bool) -> webdriver.Chrome:
    """Starts Chrome. Selenium (4.11+) downloads the matching ChromeDriver itself."""
    options = Options()
    if headless:
        options.add_argument("--headless=new")
        options.add_argument("--window-size=1280,900")
    else:
        # Keep the window open afterwards so you can check the bookings.
        options.add_experimental_option("detach", True)
    browser = os.getenv("BROWSER_PATH")  # e.g. Brave's brave.exe
    if browser:
        options.binary_location = browser
    return webdriver.Chrome(options=options)


# ==========================================
# Booking steps
# ==========================================

def login(driver) -> None:
    """Navigates to the portal and logs in with institutional credentials."""
    log.info("Navigating to gym portal…")
    driver.get(BASE_URL)

    login_link = WebDriverWait(driver, 10).until(
        EC.presence_of_element_located(
            (By.LINK_TEXT, "Σύνδεση με ιδρυματικό λογαριασμό ΑΠΘ")
        )
    )
    driver.execute_script("arguments[0].click();", login_link)

    username_field = WebDriverWait(driver, 10).until(
        EC.presence_of_element_located((By.ID, "usernameUserInput"))
    )
    username_field.send_keys(USERNAME)

    password_field = driver.find_element(By.ID, "password")
    password_field.send_keys(PASSWORD)
    password_field.send_keys(Keys.RETURN)

    log.info("Login submitted — waiting for redirect…")
    try:
        WebDriverWait(driver, 20).until(EC.staleness_of(password_field))
    except Exception:
        raise RuntimeError(
            "Login did not go through (wrong AUTH_USERNAME/AUTH_PASSWORD, "
            "or the login page changed)."
        )
    time.sleep(2)


def open_court_reservations(driver) -> None:
    """Clicks the 'Court Reservations' tile if present."""
    try:
        wait_and_click(
            driver,
            By.XPATH,
            "//a[.//h2[text()='Κρατήσεις Γηπέδων']]",
        )
        log.info("Entered Court Reservations section.")
    except Exception:
        log.info("'Court Reservations' tile not found — assuming correct page.")


def select_fitness_center(driver) -> None:
    """Selects the Fitness Center facility and advances to the date step."""
    wait_and_click(
        driver,
        By.XPATH,
        "//*[contains(text(), 'Αίθουσα Fitness Center')]",
        timeout=15,
    )
    wait_and_click(
        driver,
        By.XPATH,
        "//button[contains(., 'Ημερομηνία & Ώρα')]",
    )
    log.info("Fitness Center selected.")


def select_date(driver, target_date: datetime.date) -> bool:
    """Clicks the target date on the calendar. Returns False if unavailable."""
    label = date_label(target_date)
    try:
        wait_and_click(driver, By.XPATH, f"//span[@aria-label='{label}']", timeout=5)
        log.info("Date selected: %s", label)
        return True
    except Exception:
        log.warning("Date %s not clickable on calendar — skipping.", label)
        return False


def select_time_slot(driver, times: list[str]) -> tuple[bool, str]:
    """
    Iterates through the preferred times and picks the first available slot.
    Returns (success, selected_time_str).
    """
    for time_str in times:
        log.info("  Checking slot %s…", time_str)
        try:
            time_element = WebDriverWait(driver, 2).until(
                EC.element_to_be_clickable(
                    (By.XPATH, f"//*[contains(text(), '{time_str}')]")
                )
            )
            js_click(driver, time_element)

            # Confirm the UI advanced to the details step
            WebDriverWait(driver, 3).until(
                EC.element_to_be_clickable((By.ID, "details-step"))
            )
            log.info("  Slot %s confirmed.", time_str)
            return True, time_str

        except Exception:
            log.info("  Slot %s unavailable — trying next…", time_str)

    return False, ""


def finalize_booking(driver, dry_run: bool) -> None:
    """Clicks through Personal Details → Overview → Book Now."""
    wait_and_click(driver, By.ID, "details-step")
    log.info("Personal Details step passed.")

    wait_and_click(driver, By.ID, "overview-step")
    log.info("Overview step passed.")

    if dry_run:
        log.info("Dry run — stopping before 'Book Now'.")
        return
    time.sleep(2)
    wait_and_click(driver, By.ID, "booking-step")
    log.info("Booking confirmed!")


def reset_to_reservations(driver) -> None:
    """Returns to the reservations page for the next booking iteration."""
    try:
        wait_and_click(
            driver,
            By.XPATH,
            "//a[contains(@class, 'new-appointment-btn') and contains(@href, 'reservations')]",
        )
        log.info("Reset via 'New Booking' button.")
    except Exception:
        log.warning("'New Booking' button not found — forcing URL reset.")
        driver.get(BASE_URL)
    time.sleep(3)


# ==========================================
# Main orchestration
# ==========================================

def book_week(driver, days: list[str] | None, times: list[str], dry_run: bool) -> tuple[list[str], list[str]]:
    """Books the Fitness Center for each chosen day of next week. Returns (booked, failed)."""
    open_court_reservations(driver)
    workdays = get_next_week_workdays(days)
    booked: list[str] = []
    failed: list[str] = []

    log.info("=== Starting batch booking for %d days ===", len(workdays))

    for target_date in workdays:
        label = date_label(target_date)
        log.info("--- Booking: %s ---", label)

        try:
            select_fitness_center(driver)

            if not select_date(driver, target_date):
                failed.append(f"{label}: date not available")
                reset_to_reservations(driver)
                continue

            success, chosen_time = select_time_slot(driver, times)
            if not success:
                log.error("No preferred slots available for %s — skipping.", label)
                failed.append(f"{label}: no free slot")
                reset_to_reservations(driver)
                continue

            finalize_booking(driver, dry_run)
            booked.append(f"{label} {chosen_time}")

            if not dry_run:
                send_telegram_message(
                    f"✅ Gym Booking Confirmed!\n"
                    f"📅 Date: {label}\n"
                    f"⏰ Time: {chosen_time}\n"
                    f"🏋️ Room: Fitness Center"
                )

            time.sleep(3)
            reset_to_reservations(driver)

        except Exception as e:
            log.error("Unexpected error on %s: %s — resetting session.", label, e)
            failed.append(f"{label}: error")
            driver.get(BASE_URL)
            time.sleep(3)

    return booked, failed


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Book the AUTH gym Fitness Center for next week.")
    p.add_argument("--headless", action="store_true",
                   help="run without a visible browser window (for scheduled runs)")
    p.add_argument("--dry-run", action="store_true",
                   help="go through every step but do not press 'Book Now'")
    p.add_argument("--days", default=",".join(WEEKDAYS),
                   help="comma-separated weekdays to book, e.g. mon,wed,fri (default: all)")
    p.add_argument("--times", default=",".join(PREFERRED_TIMES),
                   help="comma-separated preferred times in order, e.g. 17:30,18:30")
    a = p.parse_args()
    a.days = [d.strip().lower() for d in a.days.split(",") if d.strip()]
    bad = [d for d in a.days if d not in WEEKDAYS]
    if bad:
        p.error(f"unknown day(s): {', '.join(bad)} — use {', '.join(WEEKDAYS)}")
    a.times = [t.strip() for t in a.times.split(",") if t.strip()]
    return a


def main() -> int:
    args = parse_args()
    if not USERNAME or not PASSWORD:
        log.error("Missing AUTH_USERNAME or AUTH_PASSWORD in .env — aborting.")
        return 2

    log.info("Automation started%s.", " (dry run)" if args.dry_run else "")
    driver = build_driver(args.headless)
    booked: list[str] = []
    failed: list[str] = []

    try:
        login(driver)
        booked, failed = book_week(driver, args.days, args.times, args.dry_run)
    except Exception as e:
        log.error("%s", e)
        failed.append(str(e))
    finally:
        if args.headless:
            driver.quit()
        log.info("Execution complete.")

    log.info("Booked: %s", ", ".join(booked) or "none")
    if failed:
        log.warning("Not booked: %s", "; ".join(failed))
        if not args.dry_run:
            send_telegram_message("⚠️ Gym booking — not booked:\n" + "\n".join(failed))
    return 0 if booked else 1


if __name__ == "__main__":
    sys.exit(main())
