#!/usr/bin/env sh
# LinkedIn jobs API in one HTTP call: starts the actor, waits for it, returns the job rows as JSON.
# Needs your own Apify API token in APIFY_TOKEN. The call must finish within 300 s, so keep maxItems <= 100.
# Add ?format=csv to the URL for CSV.
curl -sS -X POST "https://api.apify.com/v2/acts/flash_scraper~linkedin-jobs-scraper/run-sync-get-dataset-items" \
  -H "Authorization: Bearer $APIFY_TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"searchQueries": ["python developer"], "location": "United States", "maxItems": 10}'
