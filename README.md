# LinkedIn Jobs Scraper: Python client, CLI and LinkedIn jobs API

**A LinkedIn jobs scraper and LinkedIn jobs API for Python, cURL and the command line: give it a job title and a location, or paste a LinkedIn job-search URL, and get the jobs back as JSON or CSV rows. No LinkedIn login, no cookies, no LinkedIn API key.**

Each job is one row with 27 columns: title, company, location, posted date, applicant count, pay when the posting
shows it, seniority, employment type, industry, Easy Apply or external, a 0-100 job score and the full description.

> **How this works.** This repository is a small client for the
> [LinkedIn Jobs Scraper](https://apify.com/flash_scraper/linkedin-jobs-scraper) actor on Apify
> (`flash_scraper/linkedin-jobs-scraper`), published by Flash Scrape, who also maintain this repo. The scraping runs
> on Apify, not on your machine: you need your own [Apify account](https://console.apify.com/sign-up) and API token,
> and **Apify bills your Apify account** per delivered job, **from $2.00 per 1,000 jobs on the Free plan** (read 2026-12-18)
> ([pricing](#pricing)). The actor reads LinkedIn's public, logged-out job search and job pages.

**Contents:** [Python quick start](#quick-start-linkedin-job-scraper-in-python) ·
[cURL](#quick-start-linkedin-jobs-api-with-curl) · [Command line](#command-line-no-dependencies) ·
[Python library](#use-it-as-a-python-library) · [Inputs](#inputs) · [Example output](#example-output) ·
[Pricing](#pricing) · [Limits](#limits) · [FAQ](#faq)

## Quick start: LinkedIn job scraper in Python

1. Create a token (Apify Console > Settings > [API & Integrations](https://console.apify.com/settings/integrations) > Create a new token; Apify shows its value only once) and put it in the `APIFY_TOKEN` environment variable.
2. `pip install apify-client`
3. Run this ([examples/quickstart.py](examples/quickstart.py)):

```python
import os
from apify_client import ApifyClient

client = ApifyClient(os.environ["APIFY_TOKEN"])
run = client.actor("flash_scraper/linkedin-jobs-scraper").call(
    run_input={"searchQueries": ["python developer"], "location": "United States", "maxItems": 10}
)
for job in client.dataset(run.default_dataset_id).iterate_items():
    print(job["jobTitle"], "|", job["companyName"], "|", job["location"], "|", job["jobUrl"])
```

This is apify-client 3.x (Python 3.11+), where `call()` returns a `Run` object. On Python 3.10 or older, pip
installs an older apify-client whose `call()` returns a dict, so use `run["defaultDatasetId"]` instead.

## Quick start: LinkedIn jobs API with cURL

One HTTP call starts the actor, waits for it and answers with the job rows as a JSON array
([examples/run_sync.sh](examples/run_sync.sh)):

```bash
curl -X POST "https://api.apify.com/v2/acts/flash_scraper~linkedin-jobs-scraper/run-sync-get-dataset-items" \
  -H "Authorization: Bearer $APIFY_TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"searchQueries": ["python developer"], "location": "United States", "maxItems": 10}'
```

Add `?format=csv` to the URL for CSV. A run-sync call must finish within 300 seconds (Apify answers HTTP 408
after that), and the actor reads job pages one at a time, about 1-2 s each, so keep `maxItems` at 100 or less per
call, or add `"scrapeJobDetails": false`. For bigger pulls, start the run asynchronously, as the command line
below does.

**Other ways to run the same actor:** the no-code form in Apify Console, reached from the
[actor page](https://apify.com/flash_scraper/linkedin-jobs-scraper) (download CSV, JSON or Excel from the Output
tab); ready-made inputs such as
[LinkedIn data analyst jobs in London to CSV](https://apify.com/flash_scraper/linkedin-jobs-scraper/examples/linkedin-data-analyst-jobs-london)
and [new LinkedIn product manager jobs alert](https://apify.com/flash_scraper/linkedin-jobs-scraper/examples/linkedin-new-pm-jobs-alert);
Apify Schedules; Apify's integrations for n8n, Make and Zapier; or an AI agent through Apify's MCP server
(`https://mcp.apify.com?tools=flash_scraper/linkedin-jobs-scraper`).

## Command line (no dependencies)

The `linkedin_jobs` package in this repo uses only the Python standard library (Python 3.9 or newer). Clone or
download the repository, then from its folder:

```bash
export APIFY_TOKEN=...   # your token: Apify Console > Settings > API & Integrations
python -m linkedin_jobs --help
python -m linkedin_jobs -q "python developer" -l "United States" -n 10 -o jobs.json
python -m linkedin_jobs -q "data analyst" -l London --date-posted week -f csv -o jobs.csv
python -m linkedin_jobs -u "https://www.linkedin.com/jobs/search/?keywords=data%20analyst&geoId=103644278" -n 50
python -m linkedin_jobs -q "product manager" -l "New York, NY" --only-new --max-charge 0.50
python -m linkedin_jobs -q "registered nurse" --input examples/extra_input.json --dry-run
```

It starts a run (`POST /v2/acts/flash_scraper~linkedin-jobs-scraper/runs`), waits for it however long it takes,
reads the rows from the run's dataset and prints the actor's status message to stderr. The token travels in the
`Authorization` header, never in a URL.

- `-n` defaults to 25 jobs per search (the actor's own default is 100).
- `-f` picks `json` (default), `jsonl` or `csv`; `-o FILE` writes to a file instead of stdout.
- `--max-charge USD` sets Apify's `maxTotalChargeUsd`, the most Apify may bill for the run ([pricing](#pricing)).
- `--input FILE` adds any other input field from the [table below](#inputs); the flags win.
- `--dry-run` prints the input and calls nothing. `--wait SECONDS` stops waiting (the run keeps going on Apify),
  and `--run-id RUN_ID` reads the rows of a run you already started.
- Exit code 0 means the run SUCCEEDED, even with 0 rows; 1 means an API error or a run that did not succeed; 2
  means bad arguments, caught before anything is started.

## Use it as a Python library

```python
from linkedin_jobs import LinkedInJobsClient

client = LinkedInJobsClient()  # reads APIFY_TOKEN
jobs = client.search("python developer", location="United States", max_items=10,
                     date_posted="week", max_total_charge_usd=0.10)
for job in jobs:
    print(job["job_score"], job["jobTitle"], job["companyName"], job["salary_text"])
```

`client.run(run_input)` takes any input from the table below and returns the finished run with its rows.
`search()` raises `RunFailedError` when a run ends FAILED, TIMED-OUT or ABORTED; the error keeps any rows the
run delivered. Run the tests with `python -m unittest` (every HTTP call is mocked).

## Inputs

The actor takes a JSON object. These are its fields (the full schema is on the actor's
[input page](https://apify.com/flash_scraper/linkedin-jobs-scraper/input-schema)); the CLI flag is in brackets
where there is one.

| Field | Type | Default | What it does |
|---|---|---|---|
| `searchQueries` (`-q`) | array | `["data analyst"]` | Job titles, skills or company keywords. Each one is its own search; results are deduped across them. |
| `location` (`-l`) | string | `"United States"` | City, state, country or zip, e.g. `London`, `Austin, TX`, `Remote`. Ignored when `locations`, `geoId` or `searchUrls` is set. |
| `searchUrls` (`-u`) | array | `[]` | LinkedIn job-search URLs copied from your browser, up to 25 per run. They replace `searchQueries`, `location`, `locations` and `geoId`; the run names any URL filter it could not use. |
| `maxItems` (`-n`) | integer | `100` (CLI: 25) | Max jobs per search, 1-1000: per query and, with `locations`, per place; per URL with `searchUrls`. |
| `locations` | array | `[]` | One search per place instead of `location`, up to 25 places. A job found under two places is delivered and billed once. |
| `geoId` | string | none | LinkedIn's numeric place id, the number after `geoId=` in a job-search URL (`103644278` is United States). Overrides `location` and `locations`. |
| `datePosted` (`--date-posted`) | string | `""` (any time) | `r3600` past hour, `r86400` past 24 hours, `r604800` past week, `r2592000` past month. |
| `experienceLevel` | array | `[]` | `1` Internship, `2` Entry, `3` Associate, `4` Mid-Senior, `5` Director. Checked on each job page's "Seniority level" (or clear title words when the employer set none); a job at another level, or whose page could not be read, is left out and not billed. |
| `contractType` | array | `[]` | Employment type hint: `F` Full-time, `P` Part-time, `C` Contract, `T` Temporary, `I` Internship. LinkedIn no longer applies it at the source, so it becomes search keywords; check `employmentType` on each row. |
| `remote` (`--remote` sends `["2"]`) | array | `[]` | Work arrangement hint: `1` On-site, `2` Remote, `3` Hybrid. `["2"]` alone keeps only listings whose title or location says remote; check `isRemote`. |
| `companyNames` | array | `[]` | Keep only listings whose company name contains one of these (case-insensitive). |
| `companyId` | array | `[]` | LinkedIn numeric company ids, the number after `f_C=` (`1441` is Google). With `searchQueries: []` it lists every posting LinkedIn shows for those companies, up to `maxItems`. |
| `titleInclude`, `titleExclude` | array | `[]` | Keep only titles containing one of these words; drop titles containing any of these. |
| `excludeAgencies` | boolean | `false` | Drop company names that look like staffing or recruiting agencies (a name-based heuristic). |
| `easyApplyOnly` (`--easy-apply`) | boolean | `false` | LinkedIn Easy Apply jobs only. |
| `under10Applicants` | boolean | `false` | Sends LinkedIn's own "Under 10 applicants" filter; rows are not re-checked against it. |
| `maxApplicants` | integer | `0` (off) | Keep only jobs with at most this many applicants; jobs that show no count are kept. |
| `requireSalary` | boolean | `false` | Keep only jobs whose page shows a base-pay range. |
| `minSalary` | integer | `0` (off) | Minimum advertised pay per year (hourly pay is annualized); jobs that show no pay are dropped. |
| `onlyNewJobs` (`--only-new`) | boolean | `false` | Monitor mode: remembers what this exact search delivered for 90 days, in a key-value store in your Apify account; later runs deliver and bill only jobs that are new since. |
| `scrapeJobDetails` (`--no-details` sends `false`) | boolean | `true` | `false` skips each job's own page: search-card fields only, much faster, same price per job. |
| `descriptionFormat` | string | `"text"` | `text`, `markdown` or `html` for `descriptionText`, at the same price. |
| `proxyConfiguration` | object | none | Optional proxy: Apify RESIDENTIAL, a country, or your own proxy URLs. Without one, requests go straight from the Apify container. |
| `webhookUrl` | string | none | A Slack, Discord, n8n, Make, Zapier or any other URL that gets a digest when a run delivers at least one row. Quiet runs send nothing. |

`titleInclude`, `titleExclude`, `companyNames`, `excludeAgencies` and remote-only are checked on the search
result cards, so a listing they drop is neither fetched nor billed.

## Example output

A real row from a 10-job test run on 2026-12-04 (`"searchQueries": ["python developer"], "location": "United
States", "maxItems": 10`), unedited except for the trimmed description and the shortened logo URL. All 10 rows
of that run, with descriptions trimmed the same way, are in
[examples/linkedin_jobs_sample.json](examples/linkedin_jobs_sample.json) and
[examples/linkedin_jobs_sample.csv](examples/linkedin_jobs_sample.csv).

```json
{
  "jobTitle": "Backend Engineer",
  "companyName": "Scribe",
  "location": "San Francisco, CA",
  "jobFunction": null,
  "isRemote": false,
  "salaryRaw": "$140,000.00/yr - $165,000.00/yr",
  "salaryMin": 140000,
  "salaryMax": 165000,
  "salaryPeriod": "year",
  "employmentType": "Full-time",
  "seniority": "Not Applicable",
  "sector": "Software Development",
  "applicants": 200,
  "applicantsText": "Over 200 applicants",
  "applyType": "EXTERNAL",
  "applyUrl": null,
  "postedDate": "2026-11-12",
  "postedTimeAgo": "3 weeks ago",
  "recruiterName": null,
  "recruiterUrl": null,
  "companyUrl": "https://www.linkedin.com/company/scribehow",
  "jobUrl": "https://www.linkedin.com/jobs/view/backend-engineer-at-scribe-4472384142",
  "descriptionText": "About Scribe Scribe is where exceptional people come to do … [trimmed for this sample: the full description is 4,738 characters]",
  "jobId": "4472384142",
  "job_score": 55,
  "companyLogo": "https://media.licdn.com/dms/image/v2/…/scribehow_logo?e=2147483647&v=beta&t=…",
  "salary_text": "$140,000–$165,000 / year"
}
```

How to read it:

- Rows come sorted by `job_score` (0-100), which favours fresh, well-documented postings with few applicants.
- `applicants` is LinkedIn's bucket, not an exact count: "Over 200 applicants" becomes `200` and "Be among the
  first 25 applicants" becomes `25`, with the wording kept in `applicantsText`. LinkedIn shows one on about 55% of
  postings (5 of the 10 sample rows).
- The pay columns are filled only when the job page shows a base-pay range (1 of the 10 sample rows).
- `seniority` is "Not Applicable" when the employer picked none; that is LinkedIn's own text.
- When a job page cannot be read, the row still ships with the search-card fields (the last sample row) and the
  run's status message says how many full records you got.

What each column holds, and how often it is filled (the fill rates are the actor's own measurements, from its
[README](https://apify.com/flash_scraper/linkedin-jobs-scraper)):

| Columns | Filled | Comes from |
|---|---|---|
| `jobTitle`, `companyName`, `location`, `postedDate`, `postedTimeAgo`, `jobUrl`, `jobId`, `companyUrl` | always | the search result card |
| `companyLogo` | when the company has a logo | the search result card |
| `isRemote`, `job_score` | always | derived; `isRemote` from the title and location only |
| `employmentType`, `seniority`, `sector`, `descriptionText` | about 100% of the job pages read | the posting's public job page |
| `applyType` (`EASY_APPLY` or `EXTERNAL`) | about 98% of the job pages read | the job page |
| `applicants`, `applicantsText` | about 55% of postings | the job page |
| `salaryRaw`, `salaryMin`, `salaryMax`, `salaryPeriod`, `salary_text` | only when the page shows a base-pay range (`salary_text` is `""` otherwise) | the job page |
| `jobFunction`, `recruiterName`, `recruiterUrl`, `applyUrl` | never: always `null`, kept so the columns stay the same | see [Limits](#limits) |

## Pricing

Pay per event: Apify bills your Apify account for each job the run delivers, plus a tiny start fee. Live prices
read 2026-12-18 from the public Apify Store API; the current ones are always on the actor's
[Pricing tab](https://apify.com/flash_scraper/linkedin-jobs-scraper/pricing).

| Apify plan | Per delivered job | Per 1,000 jobs |
|---|---|---|
| Free | $0.002 | $2.00 |
| Starter (Bronze discount) | $0.0018 | $1.80 |
| Scale (Silver discount) | $0.0016 | $1.60 |
| Business (Gold discount) | $0.0014 | $1.40 |

- **Actor start:** $0.00005 per run (one event per GB of run memory, minimum one), on every plan.
- Apify's Free plan comes with $5 of usage that renews monthly ([Apify pricing](https://apify.com/pricing)),
  which covers roughly 2,500 jobs at the Free-plan price.
- A job is billed once per run, after dedup and your filters. Reading each job's page costs nothing extra, and a
  run that delivers nothing bills no jobs (only the start fee).
- To cap a run, pass `--max-charge` (CLI), `max_total_charge_usd` (this repo's client and apify-client's
  `call()`) or the `maxTotalChargeUsd` query parameter. Apify
  [never charges above that limit](https://docs.apify.com/actors/store), and the actor then delivers only the
  best-scored jobs that fit under it.

## Limits

The actor never logs in, so anything LinkedIn keeps behind a sign-in is out of reach:

- `applyUrl` is always `null`: an external posting's Apply button is a sign-in prompt with no destination link.
- The job poster is not collected: `recruiterName` and `recruiterUrl` stay in every row but are always `null`.
- `jobFunction` is always `null`, because LinkedIn's public job pages no longer show it.
- `applicants` is a bucket rather than a count, shown on about 55% of postings.
- Pay is published on some postings only, so the salary columns are often empty.
- A personalised collection such as `/jobs/collections/recommended/` needs a login, so a URL like that is named
  in the run and not run.

And beyond that:

- LinkedIn's public search serves at most 800 results per search. A `locations` list (up to 25 places) is the way
  past that wall for a whole state or country.
- Since LinkedIn's August 2026 search change, job type and workplace type are not applied at the source. The
  actor turns them into search keywords plus a title/location check, so verify each row with `employmentType` and
  `isRemote`. `isRemote` is derived from the title and location only, never from the description.
- Job pages are read one at a time, about 1-2 s each, so full records take about 2-3 minutes per hundred jobs.
  `scrapeJobDetails: false` skips them.
- LinkedIn rate-limits automated traffic. Without a proxy a search can stop early or come back empty, and the
  run's status message says so. An empty run bills no jobs (only the start fee); its message reads like "0 jobs:
  LinkedIn's public job search could not be read for any of the 1 search(es) ... No results were billed." Retry a
  few minutes later or set `proxyConfiguration`.
- It covers LinkedIn only. For LinkedIn, Indeed and Glassdoor in one deduplicated run, the same publisher has the
  [Job Scraper API](https://apify.com/flash_scraper/multi-jobboard-scraper).
- It never applies to jobs, Easy Apply included.

**Responsible use.** The actor collects public job data only, from logged-out pages, and never signs in or
bypasses a gate. LinkedIn rate-limits aggressively and restricts automated access in its terms, so expect
occasional partial runs. Use the data for personal, research or recruiting purposes, and follow local law.

## FAQ

### Is there an official LinkedIn Jobs API?

LinkedIn's own job APIs are partner-gated. This actor is an API-shaped way to get the public listings instead:
POST your search as JSON to the run-sync endpoint ([cURL above](#quick-start-linkedin-jobs-api-with-curl)) and
the response body is the job rows, or use the Python client. No LinkedIn key or partnership is involved, only
your Apify token.

### Do I need a LinkedIn account, an li_at cookie or a proxy?

No LinkedIn account, no `li_at` cookie and no LinkedIn API key: the actor reads only LinkedIn's public,
logged-out pages, and no credential of any kind is sent to LinkedIn. You do need an Apify account and API token.
A proxy is optional; set `proxyConfiguration` when LinkedIn rate-limits you or gates your region.

### How much does it cost to scrape 1,000 LinkedIn jobs?

$2.00 on Apify's Free plan ($0.002 per delivered job), plus $0.00005 per run for the start. Paid plans pay
$1.40 to $1.80 per 1,000. Apify bills your account, and a run that delivers nothing bills no jobs.

### How many LinkedIn jobs can I get from one search?

Up to `maxItems` (1-1000) per search, and LinkedIn's public search serves at most 800 results per search. To
cover a state or a country, pass a `locations` list of up to 25 places: one search per place, and a job found
twice is delivered and billed once.

### Why does my run-sync call stop at 300 seconds?

Apify's synchronous endpoints wait at most 300 seconds and then answer HTTP 408. Job pages are read one at a
time, about 1-2 s each, so keep `maxItems` at 100 or less per call, set `scrapeJobDetails: false`, or use the
asynchronous flow: `python -m linkedin_jobs` and apify-client's `call()` wait as long as the run takes.

### How do I get only new LinkedIn jobs every day?

Schedule the actor in Apify (Schedules) with `onlyNewJobs: true`, and add a `webhookUrl` if you want a message
when new jobs land. The first run is the baseline; later runs deliver and bill only postings that are not in its
90-day memory, and a quiet run delivers nothing. On the command line, add `--only-new`.

## Guides

- [LinkedIn, Indeed and Glassdoor Jobs in One CSV or API](https://zakriaz.github.io/flash-scrape-blog/linkedin-indeed-glassdoor-jobs-one-csv/): LinkedIn, Indeed and Glassdoor jobs in one table, with the same publisher's multi-board actor.
- [Best Job Scraping APIs on Apify in 2026, Compared](https://zakriaz.github.io/flash-scrape-blog/best-job-scraping-apis-apify-2026/): a dated comparison of job scraping APIs on the Apify Store.

## License

[MIT](LICENSE). This project is not affiliated with, endorsed by or sponsored by LinkedIn.
