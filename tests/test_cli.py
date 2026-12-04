"""CLI tests. The Apify API is faked; a real network call fails the test."""

import csv
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

from linkedin_jobs import LinkedInJobsClient
from linkedin_jobs.cli import main

from tests.test_client import TOKEN, FakeApi, run_obj

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ROWS = [
    {"jobTitle": "Data Analyst", "companyName": "Acme, Inc.", "isRemote": False,
     "applicants": 25, "salaryMin": None, "job_score": 90},
    {"jobTitle": "Analytics Engineer", "companyName": "Globex", "isRemote": True,
     "applicants": None, "salaryMin": 90000.0, "job_score": 75},
]
START = ("POST", "/acts/flash_scraper~linkedin-jobs-scraper/runs", 201, run_obj("READY"))


def run_cli(argv, script):
    """Run the CLI against a fake Apify API; return (exit code, stdout, stderr, fake api)."""
    api = FakeApi(script)

    def factory(actor):
        return LinkedInJobsClient(TOKEN, actor=actor, transport=api, sleep=lambda _s: None)

    out, err = io.StringIO(), io.StringIO()
    code = main(argv, client_factory=factory, stdout=out, stderr=err)
    return code, out.getvalue(), err.getvalue(), api


class CliTest(unittest.TestCase):
    def setUp(self):
        patcher = mock.patch("urllib.request.urlopen", side_effect=AssertionError("network call in a test"))
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_help_works_as_a_module(self):
        done = subprocess.run(
            [sys.executable, "-m", "linkedin_jobs", "--help"],
            cwd=REPO_ROOT, capture_output=True, text=True, timeout=60,
        )
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("APIFY_TOKEN", done.stdout)
        self.assertIn("--max-items", done.stdout)

    def test_dry_run_needs_no_token_and_calls_nothing(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            code, out, err, api = run_cli(
                ["-q", "data analyst", "-l", "London", "-n", "10", "--date-posted", "day", "--dry-run"], [])
        self.assertEqual(code, 0, err)
        self.assertEqual(json.loads(out), {
            "searchQueries": ["data analyst"], "location": "London", "maxItems": 10, "datePosted": "r86400",
        })
        self.assertEqual(api.calls, [])

    def test_default_max_items_is_small(self):
        code, out, _, _ = run_cli(["-q", "nurse", "--dry-run"], [])
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)["maxItems"], 25)

    def test_nothing_to_search_is_refused_before_any_call(self):
        code, _, err, api = run_cli(["-l", "London"], [])
        self.assertEqual(code, 2)
        self.assertIn("nothing to search", err)
        self.assertEqual(api.calls, [])

    def test_bad_max_charge_is_refused(self):
        code, _, err, api = run_cli(["-q", "x", "--max-charge", "0"], [])
        self.assertEqual(code, 2)
        self.assertEqual(api.calls, [])

    def test_input_file_is_merged_and_flags_win(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "input.json")
            with open(path, "w", encoding="utf-8") as handle:
                json.dump({"companyNames": ["Stripe"], "maxItems": 50, "location": "Austin, TX"}, handle)
            code, out, _, _ = run_cli(["-q", "engineer", "-l", "Dallas, TX", "--input", path, "--dry-run"], [])
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out), {
            "companyNames": ["Stripe"], "maxItems": 50, "location": "Dallas, TX", "searchQueries": ["engineer"],
        })

    def test_json_run_end_to_end(self):
        code, out, err, api = run_cli(
            ["-q", "data analyst", "-l", "United States", "-n", "10", "--max-charge", "0.1"],
            [START,
             ("GET", "/actor-runs/RUN1", 200, run_obj("SUCCEEDED", message="Done - 2 jobs")),
             ("GET", "/datasets/DS1/items", 200, ROWS)],
        )
        self.assertEqual(code, 0, err)
        self.assertEqual(json.loads(out), ROWS)
        self.assertEqual(api.calls[0]["body"],
                         {"searchQueries": ["data analyst"], "location": "United States", "maxItems": 10})
        self.assertEqual(api.calls[0]["query"], {"maxTotalChargeUsd": "0.1"})
        self.assertIn("RUN1 SUCCEEDED: 2 job row(s)", err)
        self.assertIn("Done - 2 jobs", err)
        self.assertNotIn(TOKEN, out + err)

    def test_csv_file_output(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "jobs.csv")
            code, out, err, _ = run_cli(
                ["-q", "data analyst", "-f", "csv", "-o", path],
                [START,
                 ("GET", "/actor-runs/RUN1", 200, run_obj("SUCCEEDED")),
                 ("GET", "/datasets/DS1/items", 200, ROWS)],
            )
            with open(path, newline="", encoding="utf-8") as handle:
                table = list(csv.reader(handle))
        self.assertEqual(code, 0, err)
        self.assertEqual(out, "")
        self.assertEqual(table[0], ["jobTitle", "companyName", "isRemote", "applicants", "salaryMin", "job_score"])
        self.assertEqual(table[1], ["Data Analyst", "Acme, Inc.", "false", "25", "", "90"])
        self.assertEqual(table[2], ["Analytics Engineer", "Globex", "true", "", "90000.0", "75"])

    def test_stdout_with_a_legacy_code_page_gets_utf8(self):
        # A redirected stdout on Windows defaults to a code page such as cp1252.
        rows = [{"jobTitle": "Data Analyst", "salary_text": "$75,000–$150,000 / year"}]
        api = FakeApi([START, ("GET", "/actor-runs/RUN1", 200, run_obj("SUCCEEDED")),
                       ("GET", "/datasets/DS1/items", 200, rows)])
        raw = io.BytesIO()
        legacy = io.TextIOWrapper(raw, encoding="cp1252", newline="")
        code = main(
            ["-q", "data analyst"],
            client_factory=lambda actor: LinkedInJobsClient(
                TOKEN, actor=actor, transport=api, sleep=lambda _s: None),
            stdout=legacy, stderr=io.StringIO(),
        )
        legacy.flush()
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(raw.getvalue().decode("utf-8")), rows)

    def test_csv_rows_end_with_a_single_newline(self):
        code, out, _, _ = run_cli(
            ["-q", "data analyst", "-f", "csv"],
            [START, ("GET", "/actor-runs/RUN1", 200, run_obj("SUCCEEDED")),
             ("GET", "/datasets/DS1/items", 200, ROWS)],
        )
        self.assertEqual(code, 0)
        self.assertNotIn("\r", out)
        self.assertEqual(len(out.splitlines()), 3)

    def test_jsonl_output(self):
        code, out, _, _ = run_cli(
            ["-q", "data analyst", "-f", "jsonl"],
            [START, ("GET", "/actor-runs/RUN1", 200, run_obj("SUCCEEDED")),
             ("GET", "/datasets/DS1/items", 200, ROWS)],
        )
        self.assertEqual(code, 0)
        self.assertEqual([json.loads(line) for line in out.splitlines()], ROWS)

    def test_a_failed_run_still_writes_its_rows_and_exits_1(self):
        code, out, err, _ = run_cli(
            ["-q", "data analyst"],
            [START, ("GET", "/actor-runs/RUN1", 200, run_obj("ABORTED", message="Aborted")),
             ("GET", "/datasets/DS1/items", 200, ROWS[:1])],
        )
        self.assertEqual(code, 1)
        self.assertEqual(json.loads(out), ROWS[:1])
        self.assertIn("ABORTED", err)

    def test_read_an_existing_run(self):
        code, out, err, api = run_cli(
            ["--run-id", "RUN1"],
            [("GET", "/actor-runs/RUN1", 200, run_obj("SUCCEEDED")),
             ("GET", "/datasets/DS1/items", 200, ROWS)],
        )
        self.assertEqual(code, 0, err)
        self.assertEqual(json.loads(out), ROWS)
        self.assertEqual([c["method"] for c in api.calls], ["GET", "GET"])

    def test_api_error_exits_1_with_the_reason(self):
        body = {"error": {"type": "not-enough-usage-to-run-paid-actor", "message": "Not enough usage."}}
        code, out, err, _ = run_cli(
            ["-q", "data analyst"],
            [("POST", "/acts/flash_scraper~linkedin-jobs-scraper/runs", 402, body)],
        )
        self.assertEqual(code, 1)
        self.assertEqual(out, "")
        self.assertIn("402", err)
        self.assertIn("Not enough usage.", err)

    def test_missing_token_exits_1(self):
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.dict(os.environ, {}, clear=True):
            code = main(["-q", "data analyst"], stdout=out, stderr=err)
        self.assertEqual(code, 1)
        self.assertIn("APIFY_TOKEN", err.getvalue())


if __name__ == "__main__":
    unittest.main()
