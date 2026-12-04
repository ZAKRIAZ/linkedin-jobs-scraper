"""Python client and CLI for the LinkedIn Jobs Scraper actor on Apify.

The actor (https://apify.com/flash_scraper/linkedin-jobs-scraper) reads LinkedIn's public,
logged-out job search and job pages. It runs on Apify with your own Apify API token, and
Apify bills your Apify account per delivered job.
"""

__version__ = "0.1.0"

from .client import (  # noqa: E402  (after __version__, which the CLI imports)
    ACTOR_ID,
    DATE_POSTED,
    ApifyError,
    LinkedInJobsClient,
    RunFailedError,
    RunResult,
    RunWaitTimeout,
    build_input,
)

__all__ = [
    "ACTOR_ID",
    "DATE_POSTED",
    "ApifyError",
    "LinkedInJobsClient",
    "RunFailedError",
    "RunResult",
    "RunWaitTimeout",
    "__version__",
    "build_input",
]
