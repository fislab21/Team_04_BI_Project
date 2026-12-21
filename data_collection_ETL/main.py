from src.etl.daily_app_stat import scrape_daily_stats
from src.etl.clean_reviews import clean_reviews
from src.etl.review_scraper import scrape_all_reviews
from src.etl.extract import extract_telecom_v1, extract_telecom_v2

# Extract historical Telecom reviews
extract_telecom_v1("data/raw/archive/v1")
extract_telecom_v2("data/raw/archive/v2")

#scrape new Telecom reviews
scrape_all_reviews()
clean_reviews()
#scrape daily app statistics
scrape_daily_stats()
print("Archive extraction completed.")