"""Career scout job fetcher: public, no-login job feeds -> jobs.csv + jobs-raw.json.

Sources (all public APIs, no auth, no account, no browser automation):
  - Remotive     https://remotive.com/api/remote-jobs
  - RemoteOK     https://remoteok.com/api
  - HN hiring    https://hn.algolia.com/api/v1/* (latest "Who is hiring?" thread)
  - Greenhouse   https://boards-api.greenhouse.io/v1/boards/<board>/jobs (public boards)
  - Lever        https://api.lever.co/v0/postings/<company> (public boards)

Reads target keywords/locations and ATS board lists from
docs/departments/career-profile.md. Writes deterministic outputs under
.runtime/departments/career/. No applications, no outreach, no external
writes.
"""

from __future__ import annotations

import csv
import html
import json
import re
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
PROFILE = REPO / "docs" / "departments" / "career-profile.md"
OUT_DIR = REPO / ".runtime" / "departments" / "career"
USER_AGENT = "FounderOS-CareerScout/1.0"
MAX_JOBS = 120
TIMEOUT = 15
STALE_DAYS = 21
MIN_DESCRIPTION_CHARS = 400


def fetch_json(url: str):
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
    with urllib.request.urlopen(request, timeout=TIMEOUT) as response:
        return json.loads(response.read())


def profile_list(text: str, key: str) -> list[str]:
    match = re.search(rf"^{key}:\s*(.+)$", text, re.MULTILINE | re.IGNORECASE)
    return [item.strip().lower() for item in match.group(1).split(",") if item.strip()] if match else []


def strip_html(value: str, limit: int | None = None) -> str:
    text = re.sub(r"<[^>]+>", " ", html.unescape(value or ""))
    text = " ".join(text.split())
    return text[:limit] if limit else text


def as_list(value) -> list[str]:
    """Third-party 'tags' fields are usually lists but sometimes a bare string; never iterate chars."""
    if isinstance(value, list):
        return [str(v) for v in value]
    return [str(value)] if value else []


def keyword_hit(text: str, keywords: list[str]) -> bool:
    lowered = text.lower()
    return any(re.search(r"\b" + re.escape(keyword) + r"\b", lowered) for keyword in keywords)


def matched_keywords(text: str, keywords: list[str]) -> list[str]:
    lowered = text.lower()
    return [k for k in keywords if re.search(r"\b" + re.escape(k) + r"\b", lowered)]


def location_ok(location: str, wanted: list[str]) -> bool:
    if not wanted or not location.strip():
        return True
    lowered = location.lower()
    generic = ("worldwide", "anywhere", "global", "remote")
    return any(item in lowered for item in wanted) or any(item in lowered for item in generic)


def matched_locations(location: str, wanted: list[str]) -> list[str]:
    lowered = location.lower()
    return [item for item in wanted if item in lowered]


def days_old(date_str: str, now: datetime) -> float | None:
    """Age in days for a YYYY-MM-DD prefix (every fetcher already normalizes to this); None if unparseable/missing."""
    try:
        parsed = datetime.strptime(date_str[:10], "%Y-%m-%d").replace(tzinfo=timezone.utc)
    except ValueError:
        return None
    return (now - parsed).total_seconds() / 86400


def quality_gate(job: dict, keywords: list[str], now: datetime) -> tuple[bool, str | None, list[str]]:
    """Returns (kept, drop_reason, match_reasons). drop_reason in {stale, thin, no_match, None}."""
    age = days_old(job.get("posted", ""), now)
    if age is not None and age > STALE_DAYS:
        return False, "stale", []
    if age is None and job.get("posted"):  # had a date but it was unparseable — treat as stale, don't sail through
        return False, "stale", []
    description = job.get("description_snippet", "") or ""
    if len(description) < MIN_DESCRIPTION_CHARS:
        return False, "thin", []
    haystack = " ".join([job.get("title", ""), job.get("tags", ""), description])
    reasons = matched_keywords(haystack, keywords)
    if not reasons:
        return False, "no_match", []
    return True, None, reasons


def fetch_remotive(keywords: list[str], status: dict) -> list[dict]:
    jobs: list[dict] = []
    fetched = kept = 0
    error = None
    try:
        for keyword in keywords[:6]:
            payload = fetch_json("https://remotive.com/api/remote-jobs?limit=40&search=" + urllib.parse.quote(keyword))
            for job in payload.get("jobs", []):
                fetched += 1
                # remotive search matches descriptions too; require the hit in title/tags/category
                if not keyword_hit(" ".join([job.get("title", ""), " ".join(as_list(job.get("tags"))), job.get("category", "")]), keywords):
                    continue
                kept += 1
                jobs.append(
                    {
                        "source": "remotive",
                        "title": job.get("title", ""),
                        "company": job.get("company_name", ""),
                        "location": job.get("candidate_required_location", ""),
                        "salary": job.get("salary", ""),
                        "url": job.get("url", ""),
                        "posted": (job.get("publication_date", "") or "")[:10],
                        "tags": ",".join(job.get("tags", [])[:6]),
                        "description_snippet": strip_html(job.get("description", "")),
                    }
                )
    except Exception as exc:
        error = str(exc)
    status["remotive"] = {"fetched": fetched, "kept": kept, "error": error}
    return jobs


def fetch_remoteok(keywords: list[str], status: dict) -> list[dict]:
    jobs: list[dict] = []
    fetched = kept = 0
    error = None
    try:
        for job in fetch_json("https://remoteok.com/api"):
            if not isinstance(job, dict) or not job.get("position"):
                continue
            fetched += 1
            haystack = " ".join([job.get("position", ""), " ".join(as_list(job.get("tags"))), strip_html(job.get("description", ""), 500)])
            if not keyword_hit(haystack, keywords):
                continue
            kept += 1
            jobs.append(
                {
                    "source": "remoteok",
                    "title": job.get("position", ""),
                    "company": job.get("company", ""),
                    "location": job.get("location", "") or "Remote",
                    "salary": f"{job.get('salary_min') or ''}-{job.get('salary_max') or ''}".strip("-"),
                    "url": job.get("url", ""),
                    "posted": (job.get("date", "") or "")[:10],
                    "tags": ",".join((job.get("tags") or [])[:6]),
                    "description_snippet": strip_html(job.get("description", "")),
                }
            )
    except Exception as exc:
        error = str(exc)
    status["remoteok"] = {"fetched": fetched, "kept": kept, "error": error}
    return jobs


def find_hiring_thread_id(keywords: list[str]) -> str | None:
    payload = fetch_json('https://hn.algolia.com/api/v1/search_by_date?query=%22hiring%22&tags=story&hitsPerPage=30')
    for hit in payload.get("hits", []):
        title = (hit.get("title") or "").lower()
        # The recurring monthly thread is titled exactly "Ask HN: Who is hiring? (Month Year)"
        # posted by the "whoishiring" bot account -- match both, not just the phrase, since
        # unrelated Ask HN posts ("who is hiring freelance developers?") also contain it.
        if hit.get("author") == "whoishiring" and "who is hiring" in title:
            return hit.get("objectID")
    return None


def fetch_hn_hiring(keywords: list[str], status: dict) -> list[dict]:
    jobs: list[dict] = []
    fetched = kept = 0
    error = None
    try:
        thread_id = find_hiring_thread_id(keywords)
        if thread_id is None:
            status["hn-hiring"] = {"fetched": 0, "kept": 0, "error": "no hiring thread found"}
            return jobs
        item = fetch_json(f"https://hn.algolia.com/api/v1/items/{thread_id}")
        for comment in item.get("children", []) or []:
            text = comment.get("text") or ""
            if not text:
                continue
            fetched += 1
            plain = strip_html(text)
            if not keyword_hit(plain, keywords):
                continue
            kept += 1
            first_line = re.split(r"[|\-–]", plain, maxsplit=1)[0].strip()[:120] or plain[:120]
            jobs.append(
                {
                    "source": "hn-hiring",
                    "title": first_line,
                    "company": "",
                    "location": "",
                    "salary": "",
                    "url": f"https://news.ycombinator.com/item?id={comment.get('id', '')}",
                    "posted": (comment.get("created_at", "") or "")[:10],
                    "tags": "",
                    "description_snippet": plain,
                }
            )
    except Exception as exc:
        error = str(exc)
        status["hn-hiring"] = {"fetched": fetched, "kept": kept, "error": error}
        return jobs
    status["hn-hiring"] = {"fetched": fetched, "kept": kept, "error": None}
    return jobs


def fetch_greenhouse(boards: list[str], keywords: list[str], status: dict) -> list[dict]:
    jobs: list[dict] = []
    for board in boards:
        fetched = kept = 0
        error = None
        try:
            payload = fetch_json(f"https://boards-api.greenhouse.io/v1/boards/{board}/jobs?content=true")
            for job in payload.get("jobs", []):
                fetched += 1
                description = strip_html(job.get("content", ""))
                haystack = " ".join([job.get("title", ""), description])
                if not keyword_hit(haystack, keywords):
                    continue
                kept += 1
                location = job.get("location") or {}
                jobs.append(
                    {
                        "source": f"greenhouse:{board}",
                        "title": job.get("title", ""),
                        "company": job.get("company_name", "") or board,
                        "location": location.get("name", "") if isinstance(location, dict) else "",
                        "salary": "",
                        "url": job.get("absolute_url", ""),
                        "posted": (job.get("updated_at", "") or "")[:10],
                        "tags": "",
                        "description_snippet": description,
                    }
                )
        except Exception as exc:
            error = str(exc)
        status[f"greenhouse:{board}"] = {"fetched": fetched, "kept": kept, "error": error}
    return jobs


def fetch_lever(companies: list[str], keywords: list[str], status: dict) -> list[dict]:
    jobs: list[dict] = []
    for company in companies:
        fetched = kept = 0
        error = None
        try:
            payload = fetch_json(f"https://api.lever.co/v0/postings/{company}?mode=json")
            if isinstance(payload, dict):
                # Lever returns {"ok": false, "error": "..."} for boards that no longer exist.
                error = payload.get("error") or "unexpected response shape"
                postings = []
            else:
                postings = payload
            for job in postings:
                fetched += 1
                description = strip_html(job.get("descriptionPlain") or job.get("description") or "")
                haystack = " ".join([job.get("text", ""), description])
                if not keyword_hit(haystack, keywords):
                    continue
                kept += 1
                categories = job.get("categories") or {}
                jobs.append(
                    {
                        "source": f"lever:{company}",
                        "title": job.get("text", ""),
                        "company": company,
                        "location": categories.get("location", "") if isinstance(categories, dict) else "",
                        "salary": "",
                        "url": job.get("hostedUrl", ""),
                        "posted": (datetime.fromtimestamp(job["createdAt"] / 1000, tz=timezone.utc).strftime("%Y-%m-%d") if isinstance(job.get("createdAt"), (int, float)) else ""),
                        "tags": "",
                        "description_snippet": description,
                    }
                )
        except Exception as exc:
            error = str(exc)
        status[f"lever:{company}"] = {"fetched": fetched, "kept": kept, "error": error}
    return jobs


def main() -> int:
    profile_text = PROFILE.read_text(encoding="utf-8") if PROFILE.is_file() else ""
    keywords = profile_list(profile_text, "keywords") or ["ai engineer", "llm", "machine learning", "data scientist", "ai product"]
    locations = profile_list(profile_text, "locations")
    boards = profile_list(profile_text, "ats boards") or ["anthropic", "openai", "mistral", "huggingface", "deepmind"]
    lever_companies = profile_list(profile_text, "lever companies") or ["scaleai", "retool"]

    now = datetime.now(timezone.utc)
    source_status: dict[str, dict] = {}

    jobs: list[dict] = []
    jobs += fetch_remotive(keywords, source_status)
    jobs += fetch_remoteok(keywords, source_status)
    jobs += fetch_hn_hiring(keywords, source_status)
    jobs += fetch_greenhouse(boards, keywords, source_status)
    jobs += fetch_lever(lever_companies, keywords, source_status)

    seen: set[tuple[str, str]] = set()
    filtered = []
    dropped = {"stale": 0, "thin": 0, "no_match": 0}
    for job in jobs:
        key = (job["title"].lower(), job["company"].lower())
        if key in seen or not location_ok(job["location"], locations):
            continue
        kept, reason, reasons = quality_gate(job, keywords, now)
        if not kept:
            dropped[reason] += 1
            continue
        seen.add(key)
        job["match_reasons"] = reasons + matched_locations(job["location"], locations)
        filtered.append(job)
    filtered.sort(key=lambda item: item["posted"], reverse=True)
    filtered = filtered[:MAX_JOBS]

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    fetched_at = now.isoformat()
    (OUT_DIR / "jobs-raw.json").write_text(
        json.dumps(
            {
                "fetched_at": fetched_at,
                "count": len(filtered),
                "jobs": filtered,
                "sources": source_status,
                "quality_gate": {
                    "dropped_stale": dropped["stale"],
                    "dropped_thin": dropped["thin"],
                    "dropped_no_match": dropped["no_match"],
                },
            },
            indent=2,
            sort_keys=True,
        )
        + "\n",
        encoding="utf-8",
    )
    with (OUT_DIR / "jobs.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=["source", "title", "company", "location", "salary", "url", "posted", "tags", "description_snippet", "match_reasons"],
        )
        writer.writeheader()
        for job in filtered:
            row = dict(job)
            row["match_reasons"] = ",".join(row.get("match_reasons", []))
            writer.writerow(row)
    print(
        json.dumps(
            {
                "jobs_written": len(filtered),
                "csv": str(OUT_DIR / "jobs.csv"),
                "sources": {name: s["kept"] for name, s in source_status.items()},
                "dropped": dropped,
            }
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
