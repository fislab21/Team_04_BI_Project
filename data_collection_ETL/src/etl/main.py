from extract import extract_telecom_v1, extract_telecom_v2

# Extract historical Telecom reviews
# v1_reviews = extract_telecom_v1("data/raw/archive/v1")
v2_reviews = extract_telecom_v2("data/raw/archive/v2")

print("Archive extraction completed.")