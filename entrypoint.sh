#!/bin/sh
set -e

# Run immediately on startup
echo "[$(date)] Running initial scrape..."
python /app/scraper.py

# Start cron daemon in foreground
exec cron -f
