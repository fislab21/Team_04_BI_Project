from pathlib import Path
from datetime import datetime
from zoneinfo import ZoneInfo
import time

import pandas as pd
from google_play_scraper import app


TELECOM_APPS = {
    "com.djezzy.internet": "Djezzy",
    "com.algeria.selfcare.app.android": "Ooredoo",
    "dz.mobilis.mcare": "Mobilis",
    "com.at.dz": "MY IDOOM"
}

COUNTRY = "dz"
LANGUAGE = "en"

OUTPUT_PATH = Path("data/raw/reviews/daily_app_statistics.csv")

TIMEZONE = ZoneInfo("Africa/Algiers")


def scrape_app_stats(app_id):

    details = app(
        app_id,
        lang=LANGUAGE,
        country=COUNTRY
    )

    histogram = details.get("histogram") or {}

    # Handle both dictionary and list formats
    if isinstance(histogram, dict):
        star_counts = {
            star: histogram.get(star, histogram.get(str(star), 0))
            for star in range(1, 6)
        }
    else:
        star_counts = {
            star: histogram[star - 1]
            if len(histogram) >= star else 0
            for star in range(1, 6)
        }

    # Prefer exact installs if provided by Google Play
    installs = details.get("realInstalls")

    if installs is None:
        installs = details.get("minInstalls")
        print(f"Warning: Using minimum install count for {app_id}")

    collected_at = datetime.now(TIMEZONE)

    record = {
        "app_id": app_id,
        "snapshot_date": collected_at.date().isoformat(),
        "collected_at": collected_at.isoformat(),

        "installs": installs,
        "average_score": details.get("score"),
        "total_ratings": details.get("ratings"),
        "total_reviews": details.get("reviews"),
        "app_version": details.get("version"),

        "star_1_count": star_counts[1],
        "star_2_count": star_counts[2],
        "star_3_count": star_counts[3],
        "star_4_count": star_counts[4],
        "star_5_count": star_counts[5],

        "source": "google_play"
    }

    return record


def scrape_daily_stats():

    today_records = []

    print("\nStarting daily statistics collection...\n")

    for app_id, app_name in TELECOM_APPS.items():

        try:
            print(f"Collecting: {app_name}")

            record = scrape_app_stats(app_id)

            today_records.append(record)

            print(f"Successfully collected: {app_name}")

            time.sleep(2)

        except Exception as error:
            print(f"Failed to collect {app_name}: {error}")

    if not today_records:
        print("No statistics collected.")
        return

    new_df = pd.DataFrame(today_records)

    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)

    if OUTPUT_PATH.exists():

        old_df = pd.read_csv(OUTPUT_PATH)

        combined_df = pd.concat(
            [old_df, new_df],
            ignore_index=True
        )

    else:
        combined_df = new_df

    # Unique key: app_id + snapshot_date
    combined_df = combined_df.drop_duplicates(
        subset=["app_id", "snapshot_date"],
        keep="last"
    )

    combined_df = combined_df.sort_values(
        by=["snapshot_date", "app_id"]
    )

    combined_df.to_csv(
        OUTPUT_PATH,
        index=False,
        encoding="utf-8-sig"
    )

    print("\nCollection completed.")
    print(f"Applications collected today: {len(new_df)}")
    print(f"Total records in CSV: {len(combined_df)}")
    print(f"Saved to: {OUTPUT_PATH}")


if __name__ == "__main__":
    scrape_daily_stats()