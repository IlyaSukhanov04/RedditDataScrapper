"""
Reddit Market-Research Scraper
──────────────────────────────
Fetches top posts (and their top comments) from a configurable list of
subreddits across multiple weekly windows.  Outputs both CSV and JSON
files for downstream analysis.

Usage:
    1. Copy .env.example → .env and fill in your Reddit API credentials.
    2. pip install -r requirements.txt
    3. python main.py
"""

import csv
import json
import os
import time
from datetime import datetime, timezone, timedelta
from pathlib import Path

import praw
from dotenv import load_dotenv

# ──────────────────────────────────────────────
# Configuration
# ──────────────────────────────────────────────
SUBREDDITS: list[str] = [
    "marketing",
    "entrepreneur",
    "smallbusiness",
    "startups",
]

WEEKS_BACK: int = 4                 # Number of weekly windows to cover
POSTS_PER_WEEK: int = 100           # Max posts fetched per weekly window
TOP_COMMENTS: int = 5               # Number of top-level comments to keep
OUTPUT_DIR: Path = Path("output")   # Folder for result files


# ──────────────────────────────────────────────
# Reddit client factory
# ──────────────────────────────────────────────
def create_reddit_client() -> praw.Reddit:
    """
    Build an authenticated (read-only) PRAW Reddit instance using
    credentials stored in the .env file.
    """
    load_dotenv()

    client_id = os.getenv("REDDIT_CLIENT_ID")
    client_secret = os.getenv("REDDIT_CLIENT_SECRET")
    user_agent = os.getenv("REDDIT_USER_AGENT", "MarketResearchScraper/1.0")

    if not client_id or not client_secret:
        raise EnvironmentError(
            "REDDIT_CLIENT_ID and REDDIT_CLIENT_SECRET must be set in .env. "
            "See .env.example for details."
        )

    return praw.Reddit(
        client_id=client_id,
        client_secret=client_secret,
        user_agent=user_agent,
    )


# ──────────────────────────────────────────────
# Scraping helpers
# ──────────────────────────────────────────────
def week_boundaries(weeks_back: int) -> list[tuple[float, float]]:
    """
    Return a list of (start_utc, end_utc) Unix-timestamp pairs for
    each of the last *weeks_back* complete weeks, starting from now
    and going backwards.

    Example for weeks_back=4:
        [(3 weeks ago, 2 weeks ago), (2 weeks ago, 1 week ago), ...]
    """
    now = datetime.now(timezone.utc)
    boundaries = []
    for i in range(weeks_back, 0, -1):
        start = now - timedelta(weeks=i)
        end = now - timedelta(weeks=i - 1)
        boundaries.append((start.timestamp(), end.timestamp()))
    return boundaries


def fetch_top_comments(submission: praw.models.Submission, limit: int) -> list[str]:
    """
    Return up to *limit* top-level comments sorted by score (best first).
    MoreComments objects are silently skipped to avoid extra API calls.
    """
    submission.comment_sort = "best"
    submission.comments.replace_more(limit=0)  # skip "load more" stubs

    top = sorted(
        submission.comments.list()[:50],  # only consider first 50 for speed
        key=lambda c: c.score,
        reverse=True,
    )
    return [c.body for c in top[:limit]]


def scrape_subreddit(
    reddit: praw.Reddit,
    subreddit_name: str,
    weeks_back: int = WEEKS_BACK,
    posts_per_week: int = POSTS_PER_WEEK,
    top_comments: int = TOP_COMMENTS,
) -> list[dict]:
    """
    Scrape top posts from a subreddit across multiple weekly windows.

    For each week the scraper fetches up to *posts_per_week* posts from
    the subreddit's "top" listing (time_filter='week' is used as a
    starting point, then posts are filtered by their created_utc
    against the computed week boundaries).

    Because Reddit's API only exposes fixed time filters (hour, day,
    week, month, year, all), we use 'month' to get a larger pool of
    posts and then bucket them into weekly windows ourselves.

    Returns a list of dicts, one per post.
    """
    subreddit = reddit.subreddit(subreddit_name)
    boundaries = week_boundaries(weeks_back)

    print(f"\n{'='*60}")
    print(f"  Scraping r/{subreddit_name}  ({weeks_back} weeks, "
          f"up to {posts_per_week} posts/week)")
    print(f"{'='*60}")

    # Fetch a large pool of recent "top" posts (month covers ~4 weeks).
    # We request more than we need so we can bucket them into weeks.
    pool_limit = posts_per_week * weeks_back + 200  # generous buffer
    print(f"  ↳ Fetching up to {pool_limit} top posts (time_filter='month') …")

    pool: list[praw.models.Submission] = list(
        subreddit.top(time_filter="month", limit=pool_limit)
    )
    print(f"  ↳ Retrieved {len(pool)} posts from Reddit.")

    all_posts: list[dict] = []

    for week_idx, (start_ts, end_ts) in enumerate(boundaries, start=1):
        start_dt = datetime.fromtimestamp(start_ts, tz=timezone.utc)
        end_dt = datetime.fromtimestamp(end_ts, tz=timezone.utc)
        print(f"\n  Week {week_idx}: {start_dt:%Y-%m-%d} → {end_dt:%Y-%m-%d}")

        # Filter pool to posts within this week
        week_posts = [
            p for p in pool if start_ts <= p.created_utc < end_ts
        ]
        # Sort by score (descending) and take the top N
        week_posts.sort(key=lambda p: p.score, reverse=True)
        week_posts = week_posts[:posts_per_week]

        print(f"    Found {len(week_posts)} matching posts.")

        for idx, post in enumerate(week_posts, start=1):
            comments = fetch_top_comments(post, top_comments)

            record = {
                "subreddit": subreddit_name,
                "week": week_idx,
                "week_start": start_dt.isoformat(),
                "week_end": end_dt.isoformat(),
                "rank_in_week": idx,
                "title": post.title,
                "body": post.selftext or "",
                "score": post.score,
                "upvote_ratio": post.upvote_ratio,
                "num_comments": post.num_comments,
                "url": post.url,
                "permalink": f"https://reddit.com{post.permalink}",
                "created_utc": datetime.fromtimestamp(
                    post.created_utc, tz=timezone.utc
                ).isoformat(),
                "top_comments": comments,
            }
            all_posts.append(record)

            if idx % 25 == 0:
                print(f"    … processed {idx}/{len(week_posts)} posts")

        # Small delay between weeks to be kind to the API
        time.sleep(1)

    print(f"\n  ✓ Total posts collected for r/{subreddit_name}: {len(all_posts)}")
    return all_posts


# ──────────────────────────────────────────────
# Output writers
# ──────────────────────────────────────────────
def save_json(data: list[dict], path: Path) -> None:
    """Write the full dataset to a pretty-printed JSON file."""
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
    print(f"  ✓ JSON saved → {path}  ({len(data)} records)")


def save_csv(data: list[dict], path: Path) -> None:
    """
    Write the dataset to a CSV file.  The 'top_comments' list is
    serialised as a JSON string so it survives round-tripping.
    """
    if not data:
        print("  ⚠ No data to write to CSV.")
        return

    fieldnames = list(data[0].keys())

    with open(path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        for row in data:
            # Convert the comments list to a JSON string for CSV safety
            csv_row = {**row, "top_comments": json.dumps(row["top_comments"])}
            writer.writerow(csv_row)

    print(f"  ✓ CSV  saved → {path}  ({len(data)} records)")


# ──────────────────────────────────────────────
# Main entry-point
# ──────────────────────────────────────────────
def main() -> None:
    reddit = create_reddit_client()
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")

    # Ensure the output directory exists
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    all_data: list[dict] = []

    for sub in SUBREDDITS:
        posts = scrape_subreddit(reddit, sub)
        all_data.extend(posts)

    # Write results
    json_path = OUTPUT_DIR / f"reddit_scrape_{timestamp}.json"
    csv_path = OUTPUT_DIR / f"reddit_scrape_{timestamp}.csv"

    print(f"\n{'─'*60}")
    print("  Saving results …")
    print(f"{'─'*60}")
    save_json(all_data, json_path)
    save_csv(all_data, csv_path)

    print(f"\n{'═'*60}")
    print(f"  Done!  {len(all_data)} total posts across {len(SUBREDDITS)} subreddits.")
    print(f"{'═'*60}\n")


if __name__ == "__main__":
    main()
