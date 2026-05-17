import os
import smtplib
from datetime import datetime, timedelta
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText

import requests
from dotenv import load_dotenv

load_dotenv()

KIWI_API_KEY      = os.getenv("KIWI_API_KEY")
GMAIL_USER        = os.getenv("GMAIL_USER")
GMAIL_APP_PASSWORD = os.getenv("GMAIL_APP_PASSWORD")
ALERT_EMAIL       = os.getenv("ALERT_EMAIL")
PRICE_THRESHOLD   = int(os.getenv("PRICE_THRESHOLD", "100"))

KIWI_ENDPOINT = "https://tequila.kiwi.com/v2/search"
FLY_FROM      = "city:LON"
FLY_TO        = "SKG"
CURRENCY      = "GBP"
MAX_RESULTS   = 10


def validate_config() -> bool:
    required = {
        "KIWI_API_KEY":       KIWI_API_KEY,
        "GMAIL_USER":         GMAIL_USER,
        "GMAIL_APP_PASSWORD": GMAIL_APP_PASSWORD,
        "ALERT_EMAIL":        ALERT_EMAIL,
    }
    missing = [k for k, v in required.items() if not v]
    for key in missing:
        print(f"[ERROR] Missing required env var: {key}")
    return not missing


def get_date_range() -> tuple:
    today = datetime.today()
    end   = today + timedelta(days=90)
    return today.strftime("%d/%m/%Y"), end.strftime("%d/%m/%Y")


def search_flights(date_from: str, date_to: str) -> list:
    headers = {"apikey": KIWI_API_KEY}
    params = {
        "fly_from":  FLY_FROM,
        "fly_to":    FLY_TO,
        "date_from": date_from,
        "date_to":   date_to,
        "curr":      CURRENCY,
        "price_to":  PRICE_THRESHOLD,
        "limit":     MAX_RESULTS,
        "sort":      "price",
    }
    response = requests.get(KIWI_ENDPOINT, headers=headers, params=params, timeout=15)
    response.raise_for_status()
    return response.json().get("data", [])


def parse_flight(flight: dict) -> dict:
    route     = flight.get("route", [{}])
    first_leg = route[0] if route else {}

    dep_utc = datetime.utcfromtimestamp(first_leg.get("dTime", 0))
    arr_utc = datetime.utcfromtimestamp(flight.get("aTime", 0))

    airlines = ", ".join(set(flight.get("airlines", [])))

    return {
        "price":       flight.get("price", 0),
        "airlines":    airlines or "Unknown",
        "dep_airport": first_leg.get("flyFrom", "?"),
        "dep_dt":      dep_utc.strftime("%d %b %Y %H:%M UTC"),
        "arr_dt":      arr_utc.strftime("%d %b %Y %H:%M UTC"),
        "link":        flight.get("deep_link", "#"),
    }


def print_results(flights: list) -> None:
    if not flights:
        print("No flights found under the price threshold.")
        return
    print(f"\n{'=' * 60}")
    print(f"  {len(flights)} deal(s) found: London → Thessaloniki (SKG)")
    print(f"{'=' * 60}")
    for f in flights:
        print(f"  £{f['price']:>6}  |  {f['airlines']:<22}  |  {f['dep_airport']}  |  {f['dep_dt']}")
        print(f"           Arrival: {f['arr_dt']}")
        print(f"           Book:    {f['link']}")
        print()


def build_html_email(flights: list) -> str:
    rows = ""
    for i, f in enumerate(flights):
        bg = "#f9f9f9" if i % 2 == 0 else "#ffffff"
        rows += (
            f'<tr style="background-color:{bg};">'
            f"<td style=\"padding:6px;\"><strong>£{f['price']}</strong></td>"
            f"<td style=\"padding:6px;\">{f['airlines']}</td>"
            f"<td style=\"padding:6px;\">{f['dep_airport']}</td>"
            f"<td style=\"padding:6px;\">{f['dep_dt']}</td>"
            f"<td style=\"padding:6px;\">{f['arr_dt']}</td>"
            f"<td style=\"padding:6px;\"><a href=\"{f['link']}\" style=\"color:#4a90d9;\">Book now</a></td>"
            f"</tr>\n"
        )

    return f"""<html>
<body style="font-family:sans-serif; color:#333;">
  <h2 style="color:#4a90d9;">&#9992; Flight Alert: London &rarr; Thessaloniki (SKG)</h2>
  <p>Deals found under <strong>&pound;{PRICE_THRESHOLD} GBP</strong> (one-way, per person).</p>
  <table border="1" cellpadding="0" cellspacing="0"
         style="border-collapse:collapse; width:100%; font-size:14px;">
    <thead>
      <tr style="background-color:#4a90d9; color:white; text-align:left;">
        <th style="padding:8px;">Price (GBP)</th>
        <th style="padding:8px;">Airline(s)</th>
        <th style="padding:8px;">From</th>
        <th style="padding:8px;">Departure</th>
        <th style="padding:8px;">Arrival (SKG)</th>
        <th style="padding:8px;">Book</th>
      </tr>
    </thead>
    <tbody>
{rows}    </tbody>
  </table>
  <p style="color:#999; font-size:0.8em; margin-top:16px;">
    Prices sourced from Kiwi Tequila API. Always verify the final price on the booking page.
  </p>
</body>
</html>"""


def send_email(html_body: str, lowest_price: int) -> None:
    subject = f"Flight Alert: London → Thessaloniki from £{lowest_price}"

    msg = MIMEMultipart("alternative")
    msg["Subject"] = subject
    msg["From"]    = GMAIL_USER
    msg["To"]      = ALERT_EMAIL
    msg.attach(MIMEText(html_body, "html"))

    with smtplib.SMTP("smtp.gmail.com", 587) as server:
        server.ehlo()
        server.starttls()
        server.login(GMAIL_USER, GMAIL_APP_PASSWORD)
        server.sendmail(GMAIL_USER, ALERT_EMAIL, msg.as_string())


def main() -> None:
    print(f"[{datetime.now().strftime('%Y-%m-%d %H:%M')}] Starting flight search...")

    if not validate_config():
        return

    date_from, date_to = get_date_range()
    print(f"Searching: {FLY_FROM} → {FLY_TO}  |  {date_from} – {date_to}  |  under £{PRICE_THRESHOLD}")

    try:
        raw_flights = search_flights(date_from, date_to)
    except requests.exceptions.HTTPError as e:
        print(f"[ERROR] API HTTP error: {e}")
        return
    except requests.exceptions.RequestException as e:
        print(f"[ERROR] Network error: {e}")
        return

    if not raw_flights:
        print("No deals found under the threshold. No email sent.")
        return

    flights = [parse_flight(f) for f in raw_flights]
    print_results(flights)

    lowest_price = flights[0]["price"]
    html_body    = build_html_email(flights)

    try:
        send_email(html_body, lowest_price)
        print(f"[OK] Alert email sent to {ALERT_EMAIL}")
    except smtplib.SMTPAuthenticationError:
        print("[ERROR] Gmail authentication failed. Check GMAIL_USER and GMAIL_APP_PASSWORD.")
    except smtplib.SMTPException as e:
        print(f"[ERROR] SMTP error: {e}")


if __name__ == "__main__":
    main()
