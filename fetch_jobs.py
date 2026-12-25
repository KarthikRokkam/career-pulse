#!/usr/bin/env python3
"""
CareerPulse Direct Official Portal Fetcher & Google Sheets Sync Bot.

Fetches live India jobs/internships directly from official company Workday ATS
JSON endpoints and official government recruitment portals, optionally uses the
Gemini API to extract structured details from newly discovered government
notifications, and upserts verified rows into the CareerPulse Live Tracker
Google Sheet while preserving user-edited "My Status" and "Personal Notes".
"""

from __future__ import annotations

import datetime as dt
import json
import os
import re
import sys
from typing import Any
from urllib.parse import urljoin

import gspread
import requests
from bs4 import BeautifulSoup
from google.oauth2.service_account import Credentials

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "en-IN,en;q=0.9",
}

SHEET_COLUMNS = [
    "Organization",
    "Post / Role",
    "Category",
    "Type",
    "Vacancies",
    "Last Date / Window",
    "Urgency",
    "Pay / Stipend",
    "Eligibility / Qualification",
    "Age Limit",
    "Application Fee",
    "Exam Pattern / Selection",
    "Official Cutoff / Notes",
    "Official Link",
    "My Status",
    "Personal Notes",
    "Last Verified",
]


def today_label() -> str:
    now_ist = dt.datetime.now(dt.timezone(dt.timedelta(hours=5, minutes=30)))
    return now_ist.strftime("%b %d, %Y").replace(" 0", " ")


def norm_key(org: str, title: str) -> str:
    raw = f"{org}::{title}".lower()
    return re.sub(r"[^a-z0-9]+", "", raw)


def fetch_workday_jobs(portal: dict[str, Any], cfg: dict[str, Any]) -> list[dict[str, str]]:
    """Query a company's official Workday CXS JSON endpoint directly."""
    results: list[dict[str, str]] = []
    payload = {
        "appliedFacets": {},
        "limit": 20,
        "offset": 0,
        "searchText": portal.get("search_text", "India"),
    }
    try:
        resp = requests.post(
            portal["url"],
            json=payload,
            headers={**HEADERS, "Content-Type": "application/json", "Accept": "application/json"},
            timeout=25,
        )
        resp.raise_for_status()
        data = resp.json()
    except Exception as exc:
        print(f"[WARN] Workday fetch failed for {portal['org']}: {exc}", file=sys.stderr)
        return results

    india_kw = [k.lower() for k in cfg.get("india_location_keywords", [])]
    role_kw = [k.lower() for k in cfg.get("role_keywords", [])]

    for job in data.get("jobPostings", []):
        title = (job.get("title") or "").strip()
        loc = (job.get("locationsText") or "").strip()
        posted = (job.get("postedOn") or "Rolling Review").strip()
        ext_path = (job.get("externalPath") or "").strip()
        if not title:
            continue

        hay_loc = f"{loc} {title}".lower()
        hay_role = title.lower()
        if india_kw and not any(k in hay_loc for k in india_kw):
            continue
        if role_kw and not any(k in hay_role for k in role_kw):
            continue

        role_type = "Internship" if "intern" in hay_role else "Job"
        apply_url = urljoin(portal["base_apply_url"].rstrip("/") + "/", ext_path.lstrip("/")) if ext_path else portal["base_apply_url"]

        results.append({
            "Organization": portal["org"],
            "Post / Role": title,
            "Category": "Private",
            "Type": role_type,
            "Vacancies": "",
            "Last Date / Window": f"Rolling ({posted})",
            "Urgency": "ROLLING",
            "Pay / Stipend": "Check official careers page",
            "Eligibility / Qualification": f"Location: {loc or 'India'} — verify degree & skills on official posting.",
            "Age Limit": "No age bar",
            "Application Fee": "Free",
            "Exam Pattern / Selection": "Online assessment / Technical interviews (per company)",
            "Official Cutoff / Notes": "Fetched directly from official Workday ATS",
            "Official Link": apply_url,
            "My Status": "Not Started",
            "Personal Notes": "",
            "Last Verified": today_label(),
        })
    print(f"[INFO] {portal['org']}: matched {len(results)} live roles")
    return results


def extract_govt_details_with_gemini(org: str, title: str, url: str, page_text: str) -> dict[str, str]:
    """Optional: use Gemini API (free tier) to extract structured details from an official page."""
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not api_key or not page_text:
        return {}
    try:
        from google import genai

        client = genai.Client(api_key=api_key)
        prompt = (
            "Extract official recruitment details strictly from the text below. "
            "If a field is not explicitly stated, return an empty string.\n"
            "Return valid JSON with keys: vacancies, last_date, pay, qualification, age_limit, fee, pattern.\n\n"
            f"Organization: {org}\nTitle: {title}\nURL: {url}\n\n"
            f"Text:\n{page_text[:6000]}"
        )
        resp = client.models.generate_content(
            model="gemini-2.5-flash",
            contents=prompt,
            config={"response_mime_type": "application/json"},
        )
        return json.loads(resp.text or "{}")
    except Exception as exc:
        print(f"[WARN] Gemini extraction skipped for {org}: {exc}", file=sys.stderr)
        return {}


def fetch_govt_portal_notices(portal: dict[str, Any]) -> list[dict[str, str]]:
    """Fetch official notification links directly from a .gov.in / PSU careers page."""
    results: list[dict[str, str]] = []
    try:
        resp = requests.get(portal["url"], headers=HEADERS, timeout=25)
        resp.raise_for_status()
    except Exception as exc:
        print(f"[WARN] Govt portal fetch failed for {portal['org']}: {exc}", file=sys.stderr)
        return results

    soup = BeautifulSoup(resp.text, "html.parser")
    keywords = [k.lower() for k in portal.get("keywords", [])]
    seen_titles: set[str] = set()

    for a in soup.find_all("a", href=True):
        text = re.sub(r"\s+", " ", a.get_text(" ", strip=True))
        href = a["href"].strip()
        if len(text) < 12 or len(text) > 180 or href.startswith(("javascript:", "#")):
            continue
        if keywords and not any(k in text.lower() for k in keywords):
            continue
        key = text.lower()
        if key in seen_titles:
            continue
        seen_titles.add(key)

        full_url = urljoin(portal["url"], href)
        role_type = "Internship" if portal["category"] == "Govt Internship" else "Job"
        ai_meta = extract_govt_details_with_gemini(portal["org"], text, full_url, text)

        results.append({
            "Organization": portal["org"],
            "Post / Role": text,
            "Category": portal["category"],
            "Type": role_type,
            "Vacancies": str(ai_meta.get("vacancies", "")),
            "Last Date / Window": ai_meta.get("last_date") or "Check official notice",
            "Urgency": "OPEN",
            "Pay / Stipend": ai_meta.get("pay") or "Check official notice",
            "Eligibility / Qualification": ai_meta.get("qualification") or "Verify details in official notification PDF",
            "Age Limit": ai_meta.get("age_limit") or "Check official notice",
            "Application Fee": ai_meta.get("fee") or "Check official notice",
            "Exam Pattern / Selection": ai_meta.get("pattern") or "Check official notice",
            "Official Cutoff / Notes": "Discovered directly on official portal",
            "Official Link": full_url,
            "My Status": "Not Started",
            "Personal Notes": "",
            "Last Verified": today_label(),
        })
        if len(results) >= 5:
            break

    print(f"[INFO] {portal['org']}: found {len(results)} official notice links")
    return results


def connect_sheet(spreadsheet_id: str) -> gspread.Spreadsheet:
    creds_json = os.environ.get("GOOGLE_CREDENTIALS_JSON", "").strip()
    if not creds_json:
        raise RuntimeError("Missing GOOGLE_CREDENTIALS_JSON environment variable.")
    info = json.loads(creds_json)
    scopes = [
        "https://www.googleapis.com/auth/spreadsheets",
        "https://www.googleapis.com/auth/drive",
    ]
    creds = Credentials.from_service_account_info(info, scopes=scopes)
    gc = gspread.authorize(creds)
    return gc.open_by_key(spreadsheet_id)


def sync_to_google_sheet(cfg: dict[str, Any], incoming: list[dict[str, str]]) -> None:
    if not incoming:
        print("[INFO] No new opportunities fetched; skipping sheet write.")
        return

    sh = connect_sheet(cfg["spreadsheet_id"])
    ws = sh.worksheet(cfg.get("worksheet_name", "All Opportunities"))
    existing_rows = ws.get_all_values()
    if not existing_rows:
        ws.append_row(SHEET_COLUMNS, value_input_option="USER_ENTERED")
        existing_rows = [SHEET_COLUMNS]

    headers = existing_rows[0]
    col_idx = {h.strip(): i for i, h in enumerate(headers)}

    existing_map: dict[str, int] = {}
    for r_i, row in enumerate(existing_rows[1:], start=2):
        org = row[col_idx["Organization"]] if col_idx["Organization"] < len(row) else ""
        title = row[col_idx["Post / Role"]] if col_idx["Post / Role"] < len(row) else ""
        if org or title:
            existing_map[norm_key(org, title)] = r_i

    new_rows_to_append: list[list[str]] = []
    updated_count = 0

    for item in incoming:
        k = norm_key(item["Organization"], item["Post / Role"])
        if k in existing_map:
            row_num = existing_map[k]
            # Update Last Verified & Official Link without touching My Status or Personal Notes
            ws.update_cell(row_num, col_idx["Official Link"] + 1, item["Official Link"])
            ws.update_cell(row_num, col_idx["Last Verified"] + 1, item["Last Verified"])
            updated_count += 1
        else:
            ordered = [item.get(h, "") for h in headers]
            new_rows_to_append.append(ordered)
            existing_map[k] = -1

    if new_rows_to_append:
        ws.append_rows(new_rows_to_append, value_input_option="USER_ENTERED")

    # Update Summary timestamp cell if present
    try:
        sum_ws = sh.worksheet(cfg.get("summary_sheet_name", "Summary"))
        sum_ws.update_acell("B3", f"Last Updated: {today_label()}")
    except Exception:
        pass

    print(f"[DONE] Appended {len(new_rows_to_append)} new rows, refreshed {updated_count} existing rows.")


def main() -> int:
    with open("config.json", "r", encoding="utf-8") as f:
        cfg = json.load(f)

    all_items: list[dict[str, str]] = []
    for portal in cfg.get("workday_portals", []):
        all_items.extend(fetch_workday_jobs(portal, cfg))

    for portal in cfg.get("government_portals", []):
        all_items.extend(fetch_govt_portal_notices(portal))

    if os.environ.get("DRY_RUN") == "1":
        print(json.dumps(all_items[:5], indent=2))
        print(f"[DRY_RUN] Total fetched: {len(all_items)}")
        return 0

    sync_to_google_sheet(cfg, all_items)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
