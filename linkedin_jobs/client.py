"""A small, dependency-free client for the LinkedIn Jobs Scraper actor on Apify.

The scraping itself runs on Apify, in your own Apify account: this module starts the actor
(https://apify.com/flash_scraper/linkedin-jobs-scraper) through the Apify API with your API
token, waits for the run to finish and reads the job rows from the run's default dataset.
Apify bills your account for the run at the actor's pay-per-event prices.

Only the Python standard library is used. The token is sent in the ``Authorization`` header,
never in a URL, so it does not end up in logs or tracebacks.
"""

from __future__ import annotations

import http.client
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from typing import Any, Callable, Dict, Iterable, Iterator, List, Optional, Tuple, Union

__all__ = [
    "ACTOR_ID",
    "API_BASE",
    "DATE_POSTED",
    "TERMINAL_STATUSES",
    "TOKEN_ENV",
    "ApifyError",
    "LinkedInJobsClient",
    "RunFailedError",
    "RunResult",
    "RunWaitTimeout",
    "build_input",
    "urllib_transport",
]

API_BASE = "https://api.apify.com/v2"
ACTOR_ID = "flash_scraper/linkedin-jobs-scraper"
TOKEN_ENV = "APIFY_TOKEN"
USER_AGENT = "linkedin-jobs-client/0.1.0 (python)"

#: Statuses after which an Apify run never changes again.
TERMINAL_STATUSES = frozenset({"SUCCEEDED", "FAILED", "TIMED-OUT", "ABORTED"})

#: Friendly names for the actor's ``datePosted`` codes.
DATE_POSTED = {
    "any": "",
    "hour": "r3600",
    "day": "r86400",
    "week": "r604800",
    "month": "r2592000",
}

#: ``transport(method, url, headers, body, timeout) -> (status, body)``; swap it out in tests.
Transport = Callable[[str, str, Dict[str, str], Optional[bytes], float], Tuple[int, bytes]]


class ApifyError(RuntimeError):
    """The Apify API refused a request, could not be reached, or a run did not succeed."""

    def __init__(self, message: str, status: Optional[int] = None) -> None:
        super().__init__(message)
        self.status = status


class RunWaitTimeout(ApifyError):
    """The client stopped waiting while the run was still going (the run itself keeps going)."""

    def __init__(self, run: Dict[str, Any]) -> None:
        super().__init__(
            f"stopped waiting: run {run.get('id')} is still {run.get('status')} on Apify; "
            f"its rows will be in dataset {run.get('defaultDatasetId')} when it ends"
        )
        self.run = run


@dataclass
class RunResult:
    """A finished run (the Apify run object) and the job rows it delivered."""

    run: Dict[str, Any]
    items: List[Dict[str, Any]]

    @property
    def run_id(self) -> str:
        return str(self.run.get("id", ""))

    @property
    def status(self) -> str:
        return str(self.run.get("status", ""))

    @property
    def status_message(self) -> str:
        return str(self.run.get("statusMessage") or "")

    @property
    def succeeded(self) -> bool:
        return self.status == "SUCCEEDED"


class RunFailedError(ApifyError):
    """The run ended FAILED, TIMED-OUT or ABORTED. ``result.items`` holds any rows it delivered."""

    def __init__(self, result: RunResult) -> None:
        message = f"run {result.run_id} ended {result.status}"
        if result.status_message:
            message += f": {result.status_message}"
        super().__init__(message)
        self.result = result


def urllib_transport(
    method: str, url: str, headers: Dict[str, str], body: Optional[bytes], timeout: float
) -> Tuple[int, bytes]:
    """Send one HTTP request with the standard library and return ``(status, body)``."""
    request = urllib.request.Request(url, data=body, headers=headers, method=method)
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return response.status, response.read()
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read()


def build_input(
    queries: Union[str, Iterable[str], None] = None,
    location: Optional[str] = None,
    max_items: Optional[int] = None,
    *,
    search_urls: Optional[Iterable[str]] = None,
    date_posted: Optional[str] = None,
    remote_only: bool = False,
    easy_apply_only: bool = False,
    scrape_job_details: Optional[bool] = None,
    only_new_jobs: bool = False,
    extra: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Build the actor input (the same JSON the Apify Console form produces).

    Arguments left as ``None`` / ``False`` are not sent, so the actor's own defaults apply.
    ``extra`` takes any other input key from the actor's input schema (``companyNames``,
    ``locations``, ``experienceLevel``, ``webhookUrl``...); the named arguments win over it.
    """
    run_input: Dict[str, Any] = dict(extra or {})
    if queries is not None:
        if isinstance(queries, str):
            queries = [queries]
        run_input["searchQueries"] = [q.strip() for q in queries if q and q.strip()]
    if location is not None:
        run_input["location"] = location
    if search_urls:
        run_input["searchUrls"] = [u.strip() for u in search_urls if u and u.strip()]
    if max_items is not None:
        max_items = int(max_items)
        if not 1 <= max_items <= 1000:
            raise ValueError("max_items must be between 1 and 1000 (the actor's limit per search)")
        run_input["maxItems"] = max_items
    if date_posted is not None:
        code = DATE_POSTED.get(date_posted, date_posted)
        if code not in DATE_POSTED.values():
            raise ValueError(
                "date_posted must be one of " + ", ".join(sorted(DATE_POSTED))
                + " (or a raw code: r3600, r86400, r604800, r2592000)"
            )
        run_input["datePosted"] = code
    if remote_only:
        run_input["remote"] = ["2"]
    if easy_apply_only:
        run_input["easyApplyOnly"] = True
    if scrape_job_details is not None:
        run_input["scrapeJobDetails"] = bool(scrape_job_details)
    if only_new_jobs:
        run_input["onlyNewJobs"] = True
    return run_input


def _usd(value: float) -> str:
    value = float(value)
    if value <= 0:
        raise ValueError("max_total_charge_usd must be greater than 0")
    return ("%.6f" % value).rstrip("0").rstrip(".")


def _data(reply: Any) -> Dict[str, Any]:
    if not isinstance(reply, dict) or not isinstance(reply.get("data"), dict):
        raise ApifyError("unexpected reply from the Apify API (no 'data' object)")
    return reply["data"]


def _describe_error(method: str, path: str, status: int, raw: bytes) -> str:
    detail = ""
    try:
        error = json.loads(raw.decode("utf-8")).get("error") or {}
        detail = ": ".join(str(x) for x in (error.get("type"), error.get("message")) if x)
    except (ValueError, AttributeError, UnicodeDecodeError):
        detail = raw[:200].decode("utf-8", "replace").strip()
    message = f"Apify API {method} {path} answered HTTP {status}"
    if detail:
        message += f" ({detail})"
    if status == 401:
        message += ". Check that APIFY_TOKEN holds a valid Apify API token"
    elif status == 404:
        message += ". Check the actor name and the run or dataset ID"
    return message


class LinkedInJobsClient:
    """Run the LinkedIn Jobs Scraper actor with your own Apify token and read its rows.

    >>> client = LinkedInJobsClient()  # reads the APIFY_TOKEN environment variable
    >>> jobs = client.search("data analyst", location="United States", max_items=10)
    """

    def __init__(
        self,
        token: Optional[str] = None,
        *,
        actor: str = ACTOR_ID,
        api_base: str = API_BASE,
        transport: Optional[Transport] = None,
        request_timeout: float = 90.0,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        token = (token if token is not None else os.environ.get(TOKEN_ENV, "")).strip()
        if not token:
            raise ApifyError(
                f"no Apify API token: set the {TOKEN_ENV} environment variable "
                "(Apify Console > Settings > API & Integrations)"
            )
        self._token = token
        self.actor = actor
        self.api_base = api_base.rstrip("/")
        self.request_timeout = request_timeout
        self._transport = transport or urllib_transport
        self._sleep = sleep

    def __repr__(self) -> str:  # never show the token
        return f"LinkedInJobsClient(actor={self.actor!r})"

    # -- low level -------------------------------------------------------------------------

    def _request(
        self,
        method: str,
        path: str,
        params: Optional[Dict[str, Any]] = None,
        payload: Any = None,
    ) -> Any:
        url = self.api_base + path
        if params:
            url += "?" + urllib.parse.urlencode(params)
        headers = {
            "Authorization": f"Bearer {self._token}",
            "Accept": "application/json",
            "User-Agent": USER_AGENT,
        }
        body = None
        if payload is not None:
            body = json.dumps(payload).encode("utf-8")
            headers["Content-Type"] = "application/json"
        # Reads are retried on network errors, 429 and 5xx. A POST is never retried: a lost
        # reply can mean the run DID start, and a second POST would start (and bill) another.
        attempts = 4 if method == "GET" else 1
        for attempt in range(1, attempts + 1):
            try:
                status, raw = self._transport(method, url, headers, body, self.request_timeout)
            except (OSError, http.client.HTTPException) as exc:
                if attempt == attempts:
                    raise ApifyError(
                        f"Apify API {method} {path}: network error ({exc.__class__.__name__}: {exc})"
                    ) from exc
                self._sleep(2.0 * attempt)
                continue
            if (status == 429 or status >= 500) and attempt < attempts:
                self._sleep(2.0 * attempt)
                continue
            if status >= 400:
                raise ApifyError(_describe_error(method, path, status, raw), status=status)
            if not raw:
                return None
            try:
                return json.loads(raw.decode("utf-8"))
            except ValueError as exc:
                raise ApifyError(f"Apify API {method} {path}: the reply is not JSON") from exc
        raise ApifyError(f"Apify API {method} {path}: no reply")  # pragma: no cover

    def _actor_path(self) -> str:
        # "flash_scraper/linkedin-jobs-scraper" -> "flash_scraper~linkedin-jobs-scraper"
        return urllib.parse.quote(self.actor.replace("/", "~"), safe="~")

    # -- run lifecycle ---------------------------------------------------------------------

    def start(
        self, run_input: Dict[str, Any], *, max_total_charge_usd: Optional[float] = None
    ) -> Dict[str, Any]:
        """Start a run and return the Apify run object (``id``, ``status``, ``defaultDatasetId``...).

        ``max_total_charge_usd`` is Apify's ``maxTotalChargeUsd`` limit: the run stops
        gracefully when it is reached and Apify never charges above it.
        """
        params: Dict[str, Any] = {}
        if max_total_charge_usd is not None:
            params["maxTotalChargeUsd"] = _usd(max_total_charge_usd)
        return _data(self._request("POST", f"/acts/{self._actor_path()}/runs", params, run_input))

    def get_run(self, run_id: str, *, wait_secs: int = 0) -> Dict[str, Any]:
        """Return the run object; ``wait_secs`` (0-60) lets Apify hold the reply until it ends."""
        params = {"waitForFinish": max(0, min(60, int(wait_secs)))} if wait_secs else None
        return _data(self._request("GET", f"/actor-runs/{urllib.parse.quote(run_id)}", params))

    def wait(self, run_id: str, *, max_wait_secs: Optional[float] = None) -> Dict[str, Any]:
        """Poll until the run ends and return it; raise ``RunWaitTimeout`` after ``max_wait_secs``."""
        deadline = None if max_wait_secs is None else time.monotonic() + max_wait_secs
        while True:
            wait_secs = 60
            if deadline is not None:
                wait_secs = max(0, min(60, int(deadline - time.monotonic())))
            run = self.get_run(run_id, wait_secs=wait_secs)
            if run.get("status") in TERMINAL_STATUSES:
                return run
            if deadline is not None and time.monotonic() >= deadline:
                raise RunWaitTimeout(run)
            self._sleep(1.0)

    def iter_items(self, dataset_id: str, *, page_size: int = 1000) -> Iterator[Dict[str, Any]]:
        """Yield every row of a dataset, page by page, in the dataset's order (best-scored first)."""
        offset = 0
        path = f"/datasets/{urllib.parse.quote(dataset_id)}/items"
        while True:
            page = self._request(
                "GET",
                path,
                {"format": "json", "skipHidden": "true", "offset": offset, "limit": page_size},
            )
            if page is None:
                return
            if not isinstance(page, list):
                raise ApifyError(f"Apify API GET {path}: expected a JSON array of rows")
            for item in page:
                yield item
            if len(page) < page_size:
                return
            offset += len(page)

    def run(
        self,
        run_input: Dict[str, Any],
        *,
        max_total_charge_usd: Optional[float] = None,
        max_wait_secs: Optional[float] = None,
    ) -> RunResult:
        """Start a run, wait for it to end and read its rows, whatever status it ended with."""
        run = self.start(run_input, max_total_charge_usd=max_total_charge_usd)
        if run.get("status") not in TERMINAL_STATUSES:
            run = self.wait(run["id"], max_wait_secs=max_wait_secs)
        return RunResult(run=run, items=list(self.iter_items(run["defaultDatasetId"])))

    def search(
        self,
        queries: Union[str, Iterable[str], None] = None,
        location: Optional[str] = None,
        max_items: Optional[int] = 25,
        *,
        max_total_charge_usd: Optional[float] = None,
        max_wait_secs: Optional[float] = None,
        **options: Any,
    ) -> List[Dict[str, Any]]:
        """Run one search and return the job rows, best-scored first.

        ``options`` are the keyword arguments of :func:`build_input` (``search_urls``,
        ``date_posted``, ``remote_only``, ``easy_apply_only``, ``scrape_job_details``,
        ``only_new_jobs``, ``extra``). Raises ``RunFailedError`` (which carries any rows the
        run delivered) when the run ends FAILED, TIMED-OUT or ABORTED.
        """
        result = self.run(
            build_input(queries, location, max_items, **options),
            max_total_charge_usd=max_total_charge_usd,
            max_wait_secs=max_wait_secs,
        )
        if not result.succeeded:
            raise RunFailedError(result)
        return result.items
