import json
import pandas as pd
from pathlib import Path


V1_COLUMN_MAPPING = {
    "review_id": "review_id",
    "app_id": "app_id",
    "lang_bucket": "language_bucket",
    "author_hash": "author_id",
    "rating": "rating",
    "review_text": "review_text",
    "thumbs_up": "likes",
    "app_version": "app_version",
    "review_date": "review_created_at",
    "reply_text": "developer_reply",
    "reply_date": "developer_reply_at"
}


import json
import pandas as pd
from pathlib import Path


TELECOM_APPS = {
    "com.djezzy.internet",
    "com.algeria.selfcare.app.android",
    "dz.mobilis.mcare",
    "com.at.dz"
}


def extract_telecom_v2(folder_path):

    folder = Path(folder_path)
    jsonl_files = list(folder.glob("*.jsonl"))

    all_reviews = []

    for file in jsonl_files:
        print(f"Reading: {file.name}")

        with open(file, "r", encoding="utf-8") as f:

            for line in f:
                if not line.strip():
                    continue

                review = json.loads(line)

                # Extract application package
                app_id = review.get("app", {}).get("package")

                # Keep only Telecom applications
                if app_id not in TELECOM_APPS:
                    continue

                developer_reply = review.get("developer_reply") or {}

                # Standardize fields to match V1
                standardized_review = {
                    "review_id": review.get("id"),
                    "app_id": app_id,
                    "language_bucket": review.get("app", {}).get("bucket"),
                    "author_id": review.get("author"),
                    "rating": review.get("stars"),
                    "review_text": review.get("text"),
                    "likes": review.get("likes"),
                    "app_version": review.get("version"),
                    "review_created_at": review.get("created_at"),
                    "developer_reply": developer_reply.get("text"),
                    "developer_reply_at": developer_reply.get("replied_at"),
                    "collected_at": review.get("scraped_at"),
                    "source_version": "v2"
                }

                all_reviews.append(standardized_review)

    # Create DataFrame
    df = pd.DataFrame(all_reviews)

    # Save extracted data
    output_folder = Path("data/extracted")
    output_folder.mkdir(parents=True, exist_ok=True)

    output_path = output_folder / "v2_reviews_raw.csv"

    df.to_csv(
        output_path,
        index=False,
        encoding="utf-8-sig"
    )

    print("\nV2 extraction completed.")
    print(f"Total Telecom reviews: {len(df)}")
    print(f"Saved to: {output_path}")

    if not df.empty:
        print("\nReviews per application:")
        print(df["app_id"].value_counts())

    return df

def extract_telecom_v1(folder_path):

    folder = Path(folder_path)
    csv_files = list(folder.glob("*.csv"))

    if not csv_files:
        raise FileNotFoundError(f"No CSV files found in {folder}")

    all_reviews = []

    # Read and combine all V1 CSV files
    for file in csv_files:

        df = pd.read_csv(file, encoding="utf-8-sig")

        all_reviews.append(df)

        print(f"Read: {file.name} ({len(df)} reviews)")

    combined_df = pd.concat(all_reviews, ignore_index=True)

    # Keep only Telecom applications
    combined_df = combined_df[
        combined_df["app_id"].isin(TELECOM_APPS)
    ].copy()

    # Standardize column names
    combined_df = combined_df.rename(
        columns=V1_COLUMN_MAPPING
    )

    # Add source information
    combined_df["source_version"] = "v1"

    # Add columns that do not exist in V1 but exist in our common schema
    combined_df["collected_at"] = pd.NA

    # Arrange columns consistently
    standard_columns = [
        "review_id",
        "app_id",
        "language_bucket",
        "author_id",
        "rating",
        "review_text",
        "likes",
        "app_version",
        "review_created_at",
        "developer_reply",
        "developer_reply_at",
        "collected_at",
        "source_version"
    ]

    combined_df = combined_df[standard_columns]

    # Save extracted and standardized V1 data
    output_path = Path("data/extracted/v1_reviews_raw.csv")
    output_path.parent.mkdir(parents=True, exist_ok=True)

    combined_df.to_csv(
        output_path,
        index=False,
        encoding="utf-8-sig"
    )

    print("\nV1 extraction completed.")
    print(f"Telecom reviews: {len(combined_df)}")
    print(f"Saved to: {output_path}")

    return combined_df