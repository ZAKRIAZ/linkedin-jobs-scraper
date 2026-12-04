"""Command line: ``python -m linkedin_jobs --help``."""

from __future__ import annotations

import argparse
import csv
import json
import os
import sys
from typing import Any, Callable, Dict, List, Optional, TextIO

from . import __version__
from .client import (
    ACTOR_ID,
    DATE_POSTED,
    TERMINAL_STATUSES,
    TOKEN_ENV,
    ApifyError,
    LinkedInJobsClient,
    RunWaitTimeout,
    build_input,
)

DEFAULT_MAX_ITEMS = 25

DESCRIPTION = f"""\
Scrape LinkedIn jobs into JSON, JSON Lines or CSV.

Runs the LinkedIn Jobs Scraper actor on Apify
({ACTOR_ID}) with YOUR Apify API token, read from
the {TOKEN_ENV} environment variable. The scraping happens on Apify, and Apify
bills your Apify account per delivered job. Prices:
https://apify.com/{ACTOR_ID}/pricing
No LinkedIn login, cookie or LinkedIn API key is used.

Rows go to stdout (or --output); progress and the run's status message go to
stderr."""

EPILOG = """\
examples:
  export APIFY_TOKEN=...   # Apify Console > Settings > API & Integrations
  python -m linkedin_jobs -q "data analyst" -l "United States" -n 10
  python -m linkedin_jobs -q "python developer" -q "data engineer" -l London \\
      --date-posted week -f csv -o jobs.csv
  python -m linkedin_jobs -u "https://www.linkedin.com/jobs/search/?keywords=data%20analyst&geoId=103644278" -n 50
  python -m linkedin_jobs -q "product manager" -l "New York, NY" --only-new --max-charge 0.50
  python -m linkedin_jobs -q "registered nurse" --input examples/extra_input.json --dry-run
  python -m linkedin_jobs --run-id RUN_ID -f csv -o jobs.csv

exit status: 0 = the run SUCCEEDED (even with 0 rows), 1 = API error or the run
did not succeed, 2 = bad arguments."""


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m linkedin_jobs",
        description=DESCRIPTION,
        epilog=EPILOG,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    search = parser.add_argument_group("what to search")
    search.add_argument(
        "-q", "--query", action="append", default=[], metavar="TEXT",
        help="job title, skill or company keyword; repeat for several searches (searchQueries)",
    )
    search.add_argument(
        "-l", "--location", metavar="PLACE",
        help="city, state, country or zip, e.g. London (location; the actor's default is United States)",
    )
    search.add_argument(
        "-u", "--url", action="append", default=[], metavar="URL",
        help="a LinkedIn job-search URL copied from your browser; repeatable (searchUrls). "
        "URLs replace --query and --location",
    )
    search.add_argument(
        "-n", "--max-items", type=int, metavar="N",
        help=f"max jobs per search, 1-1000 (maxItems; default {DEFAULT_MAX_ITEMS}, "
        "or the value in --input)",
    )
    filters = parser.add_argument_group("filters")
    filters.add_argument(
        "--date-posted", choices=list(DATE_POSTED),
        help="only jobs posted within the past hour, day, week or month (datePosted)",
    )
    filters.add_argument(
        "--remote", action="store_true",
        help="remote only: keeps listings whose title or location says remote (remote = ['2'])",
    )
    filters.add_argument(
        "--easy-apply", action="store_true", help="LinkedIn Easy Apply jobs only (easyApplyOnly)"
    )
    filters.add_argument(
        "--no-details", action="store_true",
        help="skip each job's own page: search-card fields only, much faster, same price per "
        "job (scrapeJobDetails = false)",
    )
    filters.add_argument(
        "--only-new", action="store_true",
        help="monitor mode: deliver only jobs this same search has not delivered in the last "
        "90 days (onlyNewJobs)",
    )
    filters.add_argument(
        "--input", metavar="FILE",
        help="JSON file with any other actor input keys, e.g. companyNames, locations, "
        "experienceLevel, webhookUrl; the flags above win",
    )
    output = parser.add_argument_group("output and run")
    output.add_argument(
        "-f", "--format", choices=("json", "jsonl", "csv"), default="json",
        help="output format (default: json)",
    )
    output.add_argument("-o", "--output", metavar="FILE", help="write the rows to FILE instead of stdout")
    output.add_argument(
        "--max-charge", type=float, metavar="USD",
        help="the most Apify may bill for this run, in USD (maxTotalChargeUsd)",
    )
    output.add_argument(
        "--wait", type=float, metavar="SECONDS",
        help="stop waiting after SECONDS (the run keeps going on Apify); default: wait until it ends",
    )
    output.add_argument(
        "--run-id", metavar="RUN_ID",
        help="read the rows of a run you already started instead of starting a new one",
    )
    output.add_argument(
        "--actor", default=ACTOR_ID, metavar="NAME_OR_ID",
        help=f"Apify actor to run (default: {ACTOR_ID})",
    )
    output.add_argument(
        "--dry-run", action="store_true",
        help="print the actor input as JSON and exit: no API call, no token needed",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    return parser


def compose_input(args: argparse.Namespace) -> Dict[str, Any]:
    """Merge --input FILE with the flags (flags win) into the actor input."""
    extra: Dict[str, Any] = {}
    if args.input:
        with open(args.input, encoding="utf-8") as handle:
            extra = json.load(handle)
        if not isinstance(extra, dict):
            raise ValueError(f"{args.input} must hold a JSON object")
    run_input = build_input(
        args.query or None,
        args.location,
        args.max_items,
        search_urls=args.url,
        date_posted=args.date_posted,
        remote_only=args.remote,
        easy_apply_only=args.easy_apply,
        scrape_job_details=False if args.no_details else None,
        only_new_jobs=args.only_new,
        extra=extra,
    )
    if not (run_input.get("searchQueries") or run_input.get("searchUrls") or run_input.get("companyId")):
        raise ValueError("nothing to search: give --query, --url, or an --input file with searchQueries")
    run_input.setdefault("maxItems", DEFAULT_MAX_ITEMS)
    return run_input


def _cell(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (list, dict)):
        return json.dumps(value, ensure_ascii=False)
    return str(value)


def prefer_utf8(stream: TextIO) -> None:
    """Switch a real text stream (stdout) to UTF-8 before rows are written to it.

    Rows carry characters such as "–" and "…", and on Windows a redirected stdout defaults to a
    legacy code page, which would write a jobs.json that is not valid UTF-8 (or fail outright).
    """
    reconfigure = getattr(stream, "reconfigure", None)
    encoding = (getattr(stream, "encoding", None) or "").lower().replace("-", "").replace("_", "")
    if reconfigure is not None and encoding != "utf8":
        try:
            reconfigure(encoding="utf-8")
        except (ValueError, OSError):  # pragma: no cover - a stream that cannot switch keeps its own
            pass


def write_rows(rows: List[Dict[str, Any]], fmt: str, stream: TextIO) -> None:
    """Write rows as json (an array), jsonl (one object per line) or csv (all columns)."""
    if fmt == "json":
        json.dump(rows, stream, ensure_ascii=False, indent=2)
        stream.write("\n")
    elif fmt == "jsonl":
        for row in rows:
            stream.write(json.dumps(row, ensure_ascii=False) + "\n")
    elif fmt == "csv":
        columns: List[str] = []
        for row in rows:
            columns.extend(key for key in row if key not in columns)
        # "\n" rows: a file opened with newline="" keeps them as is, and a text-mode stdout turns
        # them into the platform's line ending (the csv default "\r\n" doubles up there on Windows).
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(columns)
        for row in rows:
            writer.writerow([_cell(row.get(key)) for key in columns])
    else:  # pragma: no cover - argparse restricts the choices
        raise ValueError(f"unknown format {fmt!r}")


def main(
    argv: Optional[List[str]] = None,
    *,
    client_factory: Callable[..., LinkedInJobsClient] = LinkedInJobsClient,
    stdout: Optional[TextIO] = None,
    stderr: Optional[TextIO] = None,
) -> int:
    stdout = stdout or sys.stdout
    stderr = stderr or sys.stderr
    args = build_parser().parse_args(argv)

    # Everything that can be checked locally is checked before a run is started (and billed).
    if args.max_charge is not None and args.max_charge <= 0:
        print("error: --max-charge must be greater than 0", file=stderr)
        return 2
    if args.output and not os.path.isdir(os.path.dirname(os.path.abspath(args.output))):
        print(f"error: the folder for --output {args.output} does not exist", file=stderr)
        return 2
    if args.run_id and args.dry_run:
        print("error: --dry-run starts nothing, so it cannot be combined with --run-id", file=stderr)
        return 2
    run_input: Optional[Dict[str, Any]] = None
    if not args.run_id:
        try:
            run_input = compose_input(args)
        except (OSError, ValueError) as exc:
            print(f"error: {exc}", file=stderr)
            return 2
        if args.dry_run:
            prefer_utf8(stdout)
            json.dump(run_input, stdout, ensure_ascii=False, indent=2)
            stdout.write("\n")
            return 0

    run_id = args.run_id
    try:
        client = client_factory(actor=args.actor)
        if run_input is None:
            run = client.get_run(run_id)
            print(f"Reading run {run_id} ({run.get('status')})...", file=stderr)
        else:
            run = client.start(run_input, max_total_charge_usd=args.max_charge)
            run_id = run.get("id")
            print(
                f"Started run {run_id} of {args.actor} on Apify "
                "(billed to your Apify account per delivered job). Waiting for it to end...",
                file=stderr,
            )
        if run.get("status") not in TERMINAL_STATUSES:
            run = client.wait(run_id, max_wait_secs=args.wait)
        rows = list(client.iter_items(run["defaultDatasetId"]))
    except RunWaitTimeout as exc:
        print(f"error: {exc}", file=stderr)
        print(f"Read its rows later with: python -m linkedin_jobs --run-id {run_id}", file=stderr)
        return 1
    except ApifyError as exc:
        print(f"error: {exc}", file=stderr)
        return 1
    except KeyboardInterrupt:
        if run_id:
            print(f"\nStopped waiting. Run {run_id} keeps going on Apify; "
                  f"read its rows later with --run-id {run_id}", file=stderr)
        return 130

    if args.output:
        with open(args.output, "w", encoding="utf-8", newline="") as handle:
            write_rows(rows, args.format, handle)
    else:
        prefer_utf8(stdout)
        write_rows(rows, args.format, stdout)

    status = run.get("status")
    where = f" -> {args.output}" if args.output else ""
    print(f"Run {run_id} {status}: {len(rows)} job row(s){where}.", file=stderr)
    if run.get("statusMessage"):
        print(f"Actor status: {run['statusMessage']}", file=stderr)
    return 0 if status == "SUCCEEDED" else 1
