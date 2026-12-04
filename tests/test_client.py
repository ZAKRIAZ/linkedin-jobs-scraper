"""Client tests. Every HTTP call is answered by a fake; a real network call fails the test."""

import http.client
import io
import json
import os
import unittest
import urllib.error
import urllib.parse
from unittest import mock

from linkedin_jobs import (
    ApifyError,
    LinkedInJobsClient,
    RunFailedError,
    RunWaitTimeout,
    build_input,
)
from linkedin_jobs.client import urllib_transport

TOKEN = "test-token-not-real"
ROW_A = {"jobTitle": "Data Analyst", "companyName": "Acme", "job_score": 90, "isRemote": False}
ROW_B = {"jobTitle": "Senior Data Analyst", "companyName": "Globex", "job_score": 80, "isRemote": True}


class FakeApi:
    """Answers requests from a script of (method, path, status, payload) and records them all."""

    def __init__(self, script):
        self.script = list(script)
        self.calls = []

    def __call__(self, method, url, headers, body, timeout):
        parsed = urllib.parse.urlsplit(url)
        self.calls.append({
            "method": method,
            "url": url,
            "path": parsed.path,
            "query": dict(urllib.parse.parse_qsl(parsed.query)),
            "headers": dict(headers),
            "body": json.loads(body) if body else None,
        })
        if not self.script:
            raise AssertionError(f"unexpected request {method} {url}")
        step = self.script.pop(0)
        if isinstance(step, BaseException):
            raise step
        want_method, want_path, status, payload = step
        assert (method, parsed.path) == (want_method, "/v2" + want_path), (method, url)
        raw = payload if isinstance(payload, bytes) else json.dumps(payload).encode()
        return status, raw


def run_obj(status, run_id="RUN1", dataset_id="DS1", message=None):
    return {"data": {"id": run_id, "status": status, "defaultDatasetId": dataset_id,
                     "statusMessage": message}}


class NoNetwork(unittest.TestCase):
    """Fails any test that would reach the real network."""

    def setUp(self):
        patcher = mock.patch("urllib.request.urlopen", side_effect=AssertionError("network call in a test"))
        patcher.start()
        self.addCleanup(patcher.stop)

    def client(self, script, **kwargs):
        api = FakeApi(script)
        return LinkedInJobsClient(TOKEN, transport=api, sleep=lambda _s: None, **kwargs), api


class BuildInputTest(unittest.TestCase):
    def test_minimal_search(self):
        self.assertEqual(
            build_input("data analyst", "United States", 10),
            {"searchQueries": ["data analyst"], "location": "United States", "maxItems": 10},
        )

    def test_unset_arguments_are_left_to_the_actor(self):
        self.assertEqual(build_input(), {})

    def test_filters_map_to_actor_fields(self):
        run_input = build_input(
            ["data analyst", " ", "data engineer "], "London", 50,
            date_posted="week", remote_only=True, easy_apply_only=True,
            scrape_job_details=False, only_new_jobs=True,
        )
        self.assertEqual(run_input, {
            "searchQueries": ["data analyst", "data engineer"],
            "location": "London",
            "maxItems": 50,
            "datePosted": "r604800",
            "remote": ["2"],
            "easyApplyOnly": True,
            "scrapeJobDetails": False,
            "onlyNewJobs": True,
        })

    def test_raw_date_code_is_accepted(self):
        self.assertEqual(build_input(date_posted="r86400"), {"datePosted": "r86400"})

    def test_bad_values_raise(self):
        with self.assertRaises(ValueError):
            build_input(date_posted="yesterday")
        with self.assertRaises(ValueError):
            build_input(max_items=0)
        with self.assertRaises(ValueError):
            build_input(max_items=1001)

    def test_extra_keys_are_kept_and_named_arguments_win(self):
        run_input = build_input(
            "engineer", max_items=5,
            extra={"companyNames": ["Stripe"], "maxItems": 500, "location": "Austin, TX"},
        )
        self.assertEqual(run_input, {
            "companyNames": ["Stripe"], "maxItems": 5, "location": "Austin, TX",
            "searchQueries": ["engineer"],
        })

    def test_empty_query_list_is_sent_for_company_id_searches(self):
        run_input = build_input([], extra={"companyId": ["1441"]})
        self.assertEqual(run_input, {"companyId": ["1441"], "searchQueries": []})

    def test_search_urls(self):
        url = "https://www.linkedin.com/jobs/search/?keywords=data%20analyst&geoId=103644278"
        self.assertEqual(build_input(search_urls=[url]), {"searchUrls": [url]})


class TokenTest(NoNetwork):
    def test_token_is_required(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            with self.assertRaises(ApifyError) as ctx:
                LinkedInJobsClient()
        self.assertIn("APIFY_TOKEN", str(ctx.exception))

    def test_token_comes_from_the_environment(self):
        api = FakeApi([("GET", "/actor-runs/RUN1", 200, run_obj("SUCCEEDED"))])
        with mock.patch.dict(os.environ, {"APIFY_TOKEN": TOKEN}, clear=True):
            LinkedInJobsClient(transport=api).get_run("RUN1")
        self.assertEqual(api.calls[0]["headers"]["Authorization"], f"Bearer {TOKEN}")

    def test_repr_hides_the_token(self):
        client, _ = self.client([])
        self.assertNotIn(TOKEN, repr(client))


class RunTest(NoNetwork):
    def test_start_wait_and_read_rows(self):
        run_input = build_input("data analyst", "United States", 10)
        client, api = self.client([
            ("POST", "/acts/flash_scraper~linkedin-jobs-scraper/runs", 201, run_obj("READY")),
            ("GET", "/actor-runs/RUN1", 200, run_obj("RUNNING")),
            ("GET", "/actor-runs/RUN1", 200, run_obj("SUCCEEDED", message="Done")),
            ("GET", "/datasets/DS1/items", 200, [ROW_A, ROW_B]),
        ])
        result = client.run(run_input)

        self.assertTrue(result.succeeded)
        self.assertEqual(result.run_id, "RUN1")
        self.assertEqual(result.status_message, "Done")
        self.assertEqual(result.items, [ROW_A, ROW_B])
        start = api.calls[0]
        self.assertEqual(start["body"], run_input)
        self.assertEqual(start["headers"]["Content-Type"], "application/json")
        self.assertEqual(api.calls[1]["query"], {"waitForFinish": "60"})
        self.assertEqual(api.calls[3]["query"]["format"], "json")
        for call in api.calls:
            self.assertEqual(call["headers"]["Authorization"], f"Bearer {TOKEN}")
            self.assertNotIn(TOKEN, call["url"])

    def test_actor_id_or_name(self):
        client, api = self.client(
            [("POST", "/acts/AbCdEf123/runs", 201, run_obj("READY"))], actor="AbCdEf123")
        client.start({"searchQueries": ["x"]})
        self.assertEqual(api.calls[0]["path"], "/v2/acts/AbCdEf123/runs")

    def test_max_total_charge_is_sent_to_apify(self):
        client, api = self.client([
            ("POST", "/acts/flash_scraper~linkedin-jobs-scraper/runs", 201, run_obj("READY")),
        ])
        client.start({"searchQueries": ["x"]}, max_total_charge_usd=0.05)
        self.assertEqual(api.calls[0]["query"], {"maxTotalChargeUsd": "0.05"})
        with self.assertRaises(ValueError):
            client.start({"searchQueries": ["x"]}, max_total_charge_usd=0)

    def test_rows_are_read_page_by_page(self):
        rows = [{"jobId": str(n)} for n in range(5)]
        client, api = self.client([
            ("GET", "/datasets/DS1/items", 200, rows[0:2]),
            ("GET", "/datasets/DS1/items", 200, rows[2:4]),
            ("GET", "/datasets/DS1/items", 200, rows[4:5]),
        ])
        self.assertEqual(list(client.iter_items("DS1", page_size=2)), rows)
        self.assertEqual([c["query"]["offset"] for c in api.calls], ["0", "2", "4"])
        self.assertEqual({c["query"]["limit"] for c in api.calls}, {"2"})

    def test_empty_dataset(self):
        client, _ = self.client([("GET", "/datasets/DS1/items", 200, [])])
        self.assertEqual(list(client.iter_items("DS1")), [])

    def test_wait_gives_up_after_max_wait(self):
        client, _ = self.client([("GET", "/actor-runs/RUN1", 200, run_obj("RUNNING"))])
        with self.assertRaises(RunWaitTimeout) as ctx:
            client.wait("RUN1", max_wait_secs=0)
        self.assertEqual(ctx.exception.run["status"], "RUNNING")

    def test_search_returns_rows(self):
        client, api = self.client([
            ("POST", "/acts/flash_scraper~linkedin-jobs-scraper/runs", 201, run_obj("SUCCEEDED")),
            ("GET", "/datasets/DS1/items", 200, [ROW_A]),
        ])
        self.assertEqual(client.search("data analyst", location="London", max_items=10), [ROW_A])
        self.assertEqual(api.calls[0]["body"],
                         {"searchQueries": ["data analyst"], "location": "London", "maxItems": 10})

    def test_search_raises_on_a_failed_run_but_keeps_its_rows(self):
        client, _ = self.client([
            ("POST", "/acts/flash_scraper~linkedin-jobs-scraper/runs", 201, run_obj("READY")),
            ("GET", "/actor-runs/RUN1", 200, run_obj("TIMED-OUT", message="Timed out")),
            ("GET", "/datasets/DS1/items", 200, [ROW_A]),
        ])
        with self.assertRaises(RunFailedError) as ctx:
            client.search("data analyst")
        self.assertEqual(ctx.exception.result.items, [ROW_A])
        self.assertIn("TIMED-OUT", str(ctx.exception))


class ErrorTest(NoNetwork):
    def test_api_error_is_explained_without_the_token(self):
        body = {"error": {"type": "token-not-valid", "message": "Authentication token is not valid."}}
        client, _ = self.client([
            ("POST", "/acts/flash_scraper~linkedin-jobs-scraper/runs", 401, body),
        ])
        with self.assertRaises(ApifyError) as ctx:
            client.start({"searchQueries": ["x"]})
        self.assertEqual(ctx.exception.status, 401)
        self.assertIn("token-not-valid", str(ctx.exception))
        self.assertIn("APIFY_TOKEN", str(ctx.exception))
        self.assertNotIn(TOKEN, str(ctx.exception))

    def test_reads_are_retried_on_429_5xx_and_network_errors(self):
        client, api = self.client([
            ("GET", "/actor-runs/RUN1", 503, b"busy"),
            ConnectionResetError("reset"),
            ("GET", "/actor-runs/RUN1", 429, b""),
            ("GET", "/actor-runs/RUN1", 200, run_obj("SUCCEEDED")),
        ])
        self.assertEqual(client.get_run("RUN1")["status"], "SUCCEEDED")
        self.assertEqual(len(api.calls), 4)

    def test_a_cut_off_reply_is_retried(self):
        client, api = self.client([
            http.client.IncompleteRead(b"[{"),
            ("GET", "/datasets/DS1/items", 200, [{"jobId": "1"}]),
        ])
        self.assertEqual(list(client.iter_items("DS1")), [{"jobId": "1"}])
        self.assertEqual(len(api.calls), 2)

    def test_reads_give_up_after_four_attempts(self):
        client, api = self.client([("GET", "/actor-runs/RUN1", 500, b"")] * 4)
        with self.assertRaises(ApifyError) as ctx:
            client.get_run("RUN1")
        self.assertEqual(ctx.exception.status, 500)
        self.assertEqual(len(api.calls), 4)

    def test_starting_a_run_is_never_retried(self):
        # A lost reply can mean the run started: a second POST would start (and bill) another.
        client, api = self.client([
            ("POST", "/acts/flash_scraper~linkedin-jobs-scraper/runs", 503, b"busy"),
        ])
        with self.assertRaises(ApifyError):
            client.start({"searchQueries": ["x"]})
        self.assertEqual(len(api.calls), 1)

    def test_network_error_on_start_is_reported(self):
        client, api = self.client([ConnectionResetError("reset")])
        with self.assertRaises(ApifyError) as ctx:
            client.start({"searchQueries": ["x"]})
        self.assertIn("network error", str(ctx.exception))
        self.assertEqual(len(api.calls), 1)


class _FakeResponse(io.BytesIO):
    status = 201

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class UrllibTransportTest(unittest.TestCase):
    def test_token_travels_in_the_header_not_the_url(self):
        seen = {}

        def fake_urlopen(request, timeout):
            seen["request"], seen["timeout"] = request, timeout
            return _FakeResponse(b'{"data": {}}')

        with mock.patch("urllib.request.urlopen", side_effect=fake_urlopen):
            status, body = urllib_transport(
                "POST", "https://api.apify.com/v2/acts/a~b/runs",
                {"Authorization": f"Bearer {TOKEN}", "Content-Type": "application/json"},
                b"{}", 30,
            )
        request = seen["request"]
        self.assertEqual((status, body), (201, b'{"data": {}}'))
        self.assertEqual(request.get_method(), "POST")
        self.assertEqual(request.get_header("Authorization"), f"Bearer {TOKEN}")
        self.assertNotIn(TOKEN, request.full_url)
        self.assertEqual(seen["timeout"], 30)

    def test_http_errors_come_back_as_status_and_body(self):
        error = urllib.error.HTTPError(
            "https://api.apify.com/v2/actor-runs/x", 404, "Not Found", {}, io.BytesIO(b'{"error": {}}'))
        with mock.patch("urllib.request.urlopen", side_effect=error):
            status, body = urllib_transport("GET", "https://api.apify.com/v2/actor-runs/x", {}, None, 5)
        self.assertEqual((status, body), (404, b'{"error": {}}'))


if __name__ == "__main__":
    unittest.main()
