import os
import pandas as pd

files = [
	"data/extracted/v1_reviews_raw.csv",
	"data/extracted/v2_reviews_raw.csv",
	"data/raw/reviews/new_reviews.csv"
]
telecom_apps = {
	"com.djezzy.internet",
	"com.algeria.selfcare.app.android",
	"dz.mobilis.mcare",
	"com.at.dz"
}
timezone = "Africa/Algiers"

def clean_reviews():
	cleaned_reviews = []

	for file in files:
		reviews = pd.read_csv(file)
		if "v1_" in file:
			for column in ["review_created_at", "developer_reply_at"]:
				reviews[column] = pd.to_datetime(
					reviews[column], format="%d/%m/%Y %H:%M:%S", errors="coerce"
				).dt.tz_localize(timezone)
		elif "v2_" in file:
				for column in ["review_created_at", "developer_reply_at"]:
					reviews[column] = pd.to_datetime(
						pd.to_numeric(reviews[column], errors="coerce"),
						unit="s", utc=True
					).dt.tz_convert(timezone)
		else:
				for column in ["review_created_at", "developer_reply_at"]:
					reviews[column] = pd.to_datetime(
						reviews[column], errors="coerce"
					).dt.tz_localize(timezone)

		reviews["collected_at"] = pd.to_datetime(
			reviews["collected_at"], utc=True, errors="coerce"
		).dt.tz_convert(timezone)
		cleaned_reviews.append(reviews)

	final_reviews = pd.concat(cleaned_reviews, ignore_index=True)
	reviews_with_id = final_reviews[final_reviews["review_id"].notna()]
	reviews_without_id = final_reviews[final_reviews["review_id"].isna()]
	reviews_with_id = reviews_with_id.groupby(
		"review_id", as_index=False, sort=False
	).last()
	final_reviews = pd.concat([reviews_with_id, reviews_without_id], ignore_index=True)

	required_columns = {
		"review_id", "app_id", "language_bucket", "author_id", "rating",
		"review_text", "likes", "app_version", "review_created_at",
		"developer_reply", "developer_reply_at", "collected_at", "source_version"
	}
	if not required_columns.issubset(final_reviews.columns):
		raise ValueError("Some required review columns are missing")

	checks = {
		"ratings are between 1 and 5": final_reviews["rating"].dropna().between(1, 5).all(),
		"reviews belong to Telecom apps": final_reviews["app_id"].isin(telecom_apps).all(),
		"review dates are present": final_reviews["review_created_at"].notna().all(),
		"all dates use Algeria time": all(
			str(final_reviews[column].dt.tz) == timezone
			for column in ["review_created_at", "developer_reply_at", "collected_at"]
		),
		"review dates are not in the future": (
			final_reviews["review_created_at"].dropna()
			<= pd.Timestamp.now(tz=timezone)
		).all(),
		"review IDs are unique": final_reviews["review_id"].dropna().is_unique
	}
	for check, passed in checks.items():
		if not passed:
			raise ValueError(f"Review quality check failed: {check}")

	final_reviews = final_reviews.drop(columns=["language_bucket"])
	os.makedirs("data/final", exist_ok=True)
	final_reviews.to_csv("data/final/final_reviews.csv", index=False, encoding="utf-8-sig")

	print(f"Saved {len(final_reviews)} reviews to data/final/final_reviews.csv")


if __name__ == "__main__":
	clean_reviews()
