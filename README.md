# Reddit Market-Research Scraper

A Python CLI tool that scrapes top posts and comments from Reddit using [PRAW](https://praw.readthedocs.io/), designed for market-research workflows.

## Features

- Fetches **top posts** from configurable subreddits across multiple weekly windows (default: last 4 weeks × 100 posts/week).
- Extracts **title, body, upvote ratio, score**, and the **top 5 comments** per post.
- Saves results as both **CSV** and **JSON** (timestamped filenames).
- Credentials stored securely via `.env` (git-ignored).

## Quick Start

```bash
# 1. Install dependencies
pip install -r requirements.txt

# 2. Set up credentials
cp .env.example .env
# Edit .env with your Reddit app credentials
# (Create one at https://www.reddit.com/prefs/apps → "script" type)

# 3. Run
python main.py
```

Output files appear in the `output/` directory.

## Configuration

Edit the constants at the top of `main.py`:

| Variable | Default | Description |
|---|---|---|
| `SUBREDDITS` | `["marketing", "entrepreneur", …]` | List of subreddits to scrape |
| `WEEKS_BACK` | `4` | Weekly windows to cover |
| `POSTS_PER_WEEK` | `100` | Max posts per window |
| `TOP_COMMENTS` | `5` | Top-level comments to keep |

## Output Schema

Each record contains:

| Field | Type | Description |
|---|---|---|
| `subreddit` | string | Source subreddit |
| `week` | int | Week number (1 = oldest) |
| `title` | string | Post title |
| `body` | string | Self-text body |
| `score` | int | Net upvotes |
| `upvote_ratio` | float | Upvote ratio (0–1) |
| `num_comments` | int | Total comment count |
| `top_comments` | list[string] | Top N comment bodies |
| `url` / `permalink` | string | Links to the post |
