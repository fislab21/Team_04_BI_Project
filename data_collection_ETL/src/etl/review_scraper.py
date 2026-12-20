import pandas as pd
from google_play_scraper import reviews, Sort
import time
from pathlib import Path
from datetime import datetime
from zoneinfo import ZoneInfo



TELECOM_APPS = {
    "com.djezzy.internet": "Djezzy",
    "com.algeria.selfcare.app.android": "Ooredoo",
    "dz.mobilis.mcare": "Mobilis",
    "com.at.dz": "MY IDOOM"
}

START_DATE = datetime(2026, 12, 1)

LANGUAGES = ["en", "fr", "ar"]

COUNTRY = "dz"
REVIEWS_PER_REQUEST = 200

OUTPUT_PATH = Path("data/raw/reviews/new_reviews.csv")


def scrape_app_reviews(app_id, app_name, language):

    print(f"\nScraping {app_name} ({language})...")

    collected_reviews = []
    continuation_token = None

    while True:

        result, continuation_token = reviews(
            app_id,
            lang=language,
            country=COUNTRY,
            sort=Sort.NEWEST,
            count=REVIEWS_PER_REQUEST,
            continuation_token=continuation_token
        )

        if not result:
            break

        stop_scraping = False

        for review in result:

            review_date = review.get("at")

            if review_date is None:
                continue

            # Stop when we reach reviews older than Dec 1
            if review_date.replace(tzinfo=None) < START_DATE:
                stop_scraping = True
                continue

            collected_reviews.append({
                "review_id": review.get("reviewId"),
                "app_id": app_id,
                "language_bucket": language,
                "author_id": review.get("userName"),
                "rating": review.get("score"),
                "review_text": review.get("content"),
                "likes": review.get("thumbsUpCount"),
                "app_version": (
                    review.get("reviewCreatedVersion")
                    or review.get("appVersion")
                ),
                "review_created_at": review_date,
                "developer_reply": review.get("replyContent"),
                "developer_reply_at": review.get("repliedAt"),
                "collected_at": datetime.now(
                    ZoneInfo("Africa/Algiers")
                ),
                "source_version": "new"
            })

        print(f"Collected so far: {len(collected_reviews)}")

        if stop_scraping or continuation_token is None:
            break

        time.sleep(1)

    return collected_reviews


def scrape_all_reviews():

    all_reviews = []

    for app_id, app_name in TELECOM_APPS.items():

        for language in LANGUAGES:

            try:
                app_reviews = scrape_app_reviews(
                    app_id,
                    app_name,
                    language
                )

                all_reviews.extend(app_reviews)

            except Exception as error:
                print(
                    f"Error scraping {app_name} "
                    f"({language}): {error}"
                )

    new_df = pd.DataFrame(all_reviews)

    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)

    # Load previous collection if it exists
    if OUTPUT_PATH.exists():

        old_df = pd.read_csv(OUTPUT_PATH)

        combined_df = pd.concat(
            [old_df, new_df],
            ignore_index=True
        )

    else:
        combined_df = new_df

    if not combined_df.empty:

        # Keep the latest collected version of each review
        combined_df = combined_df.drop_duplicates(
            subset=["review_id"],
            keep="last"
        )

        combined_df.to_csv(
            OUTPUT_PATH,
            index=False,
            encoding="utf-8-sig"
        )

    print("\nReview scraping completed.")
    print(f"New reviews collected: {len(new_df)}")
    print(f"Total unique reviews saved: {len(combined_df)}")
    print(f"Output: {OUTPUT_PATH}")


