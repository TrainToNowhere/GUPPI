#!/usr/bin/env python3
"""E111: does a calendar keep its hours? Invented Outlook-style ICS through ics_sync's own parsing.

    .venv/bin/python curious-agent/tools/calendar_time.py

Cases, each with the local wall-clock time it must arrive as (this machine's zone, Europe/Berlin):
- a weekly 09:00 series in "W. Europe Standard Time" (Outlook's Windows zone name, with its VTIMEZONE) across the
  change to summer time on 2027-03-28 and back on 2027-10-31;
- the same series with an IANA TZID;
- an event written in UTC ("Z") on both sides of the change;
- an all-day event;
- a series whose one occurrence after the change was moved (RECURRENCE-ID).
No network, no user data. Prints each occurrence and whether its hour is right.
"""
import sys
from datetime import datetime

from guppi.services import ics_sync

VTZ = """BEGIN:VTIMEZONE
TZID:W. Europe Standard Time
BEGIN:STANDARD
DTSTART:16010101T030000
TZOFFSETFROM:+0200
TZOFFSETTO:+0100
RRULE:FREQ=YEARLY;INTERVAL=1;BYDAY=-1SU;BYMONTH=10
END:STANDARD
BEGIN:DAYLIGHT
DTSTART:16010101T020000
TZOFFSETFROM:+0100
TZOFFSETTO:+0200
RRULE:FREQ=YEARLY;INTERVAL=1;BYDAY=-1SU;BYMONTH=3
END:DAYLIGHT
END:VTIMEZONE"""

EVENTS = """BEGIN:VEVENT
UID:win-weekly
SUMMARY:Jour fixe (Windows zone)
DTSTART;TZID=W. Europe Standard Time:20270315T090000
DTEND;TZID=W. Europe Standard Time:20270315T093000
RRULE:FREQ=WEEKLY;COUNT=4
END:VEVENT
BEGIN:VEVENT
UID:iana-weekly
SUMMARY:Jour fixe (IANA)
DTSTART;TZID=Europe/Berlin:20271018T090000
DTEND;TZID=Europe/Berlin:20271018T093000
RRULE:FREQ=WEEKLY;COUNT=3
END:VEVENT
BEGIN:VEVENT
UID:utc-winter
SUMMARY:UTC winter
DTSTART:20270322T080000Z
DTEND:20270322T083000Z
END:VEVENT
BEGIN:VEVENT
UID:utc-summer
SUMMARY:UTC summer
DTSTART:20270329T070000Z
DTEND:20270329T073000Z
END:VEVENT
BEGIN:VEVENT
UID:allday
SUMMARY:Urlaub
DTSTART;VALUE=DATE:20270329
DTEND;VALUE=DATE:20270330
END:VEVENT
BEGIN:VEVENT
UID:moved
SUMMARY:Retro
DTSTART;TZID=W. Europe Standard Time:20270317T140000
DTEND;TZID=W. Europe Standard Time:20270317T150000
RRULE:FREQ=WEEKLY;COUNT=3
END:VEVENT
BEGIN:VEVENT
UID:moved
RECURRENCE-ID;TZID=W. Europe Standard Time:20270331T140000
SUMMARY:Retro (moved)
DTSTART;TZID=W. Europe Standard Time:20270331T160000
DTEND;TZID=W. Europe Standard Time:20270331T170000
END:VEVENT"""

ICS = f"BEGIN:VCALENDAR\nVERSION:2.0\nPRODID:-//Microsoft Corporation//Outlook 16.0 MIMEDIR//EN\n{VTZ}\n{EVENTS}\nEND:VCALENDAR\n"

# uid -> the local hour:minute every occurrence must have (the moved one has its own)
EXPECTED = {"win-weekly": "09:00", "iana-weekly": "09:00", "utc-winter": "09:00", "utc-summer": "09:00",
            "allday": "00:00", "moved": "14:00"}


def main() -> int:
    report = ics_sync.Report()
    events = ics_sync._events(ICS.replace("\n", "\r\n").encode(), datetime(2027, 3, 1), datetime(2027, 12, 1), report)
    wrong = 0
    for event in sorted(events, key=lambda e: e["due_at"]):
        uid = event["external_id"].split("@")[0]
        want = "16:00" if event["title"].endswith("(moved)") else EXPECTED[uid]
        got = event["due_at"].strftime("%H:%M")
        ok = got == want and (uid != "allday" or event.get("all_day"))
        wrong += not ok
        print(f"{'ok ' if ok else 'BAD'} {event['due_at']:%a %Y-%m-%d %H:%M}  {event['title']:<26} want {want}"
              + (" all-day" if event.get("all_day") else ""))
    print(f"{len(events) - wrong}/{len(events)} at the right hour")
    return 0


if __name__ == "__main__":
    sys.exit(main())
