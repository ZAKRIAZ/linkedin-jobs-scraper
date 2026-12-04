# LinkedIn jobs scraper in 10 lines: pip install apify-client, then set APIFY_TOKEN.
import os
from apify_client import ApifyClient

client = ApifyClient(os.environ["APIFY_TOKEN"])
run = client.actor("flash_scraper/linkedin-jobs-scraper").call(
    run_input={"searchQueries": ["python developer"], "location": "United States", "maxItems": 10}
)
for job in client.dataset(run.default_dataset_id).iterate_items():
    print(job["jobTitle"], "|", job["companyName"], "|", job["location"], "|", job["jobUrl"])
