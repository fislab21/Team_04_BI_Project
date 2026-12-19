# DZ Digital Pulse: Review Archive

This archive was left by the previous intern of Pulse Analytics. It contains the **public Google Play reviews** (store country: Algeria) of the 20 apps of the project. It covers reviews written from **1 January 2025, 00:00** to **30 November 2026, 23:59:59** (Africa/Algiers time).

Everything written **from 1 December 2026** must be collected by your own program (Source 2 of the project guidelines).

## Contents

```
dzpulse_archive/
├── README.md               this file
├── apps_reference.csv      the 20 apps, their provider and sector
├── v1/                     collector version 1: one CSV file per app
│   └── reviews_<package_id>.csv
└── v2/                     collector version 2: one JSON Lines file per month
    └── reviews_<YYYY-MM>.jsonl
```

## `apps_reference.csv`

| Column | Meaning |
|---|---|
| `package_id` | Google Play package ID: the natural key of an app |
| `app_name` | Name shown on Google Play (December 2026) |
| `provider` | Company or institution behind the app |
| `developer_on_store` | Developer name as written on Google Play |
| `sector_code` | `TEL`, `PST`, `MOB`, `COM` or `PUB` |
| `sector_name` | Full sector name |

## Collector version 1 (`v1/`)

- **Period:** reviews written from 2025-01-01 to 2026-06-30.
- **Format:** CSV, comma-separated, fields quoted when needed (review texts can contain commas, quotes and line breaks). UTF-8, saved from Excel.
- **One file per app.**

| Column | Meaning |
|---|---|
| `review_id` | Google Play review identifier |
| `app_id` | Package ID of the app |
| `lang_bucket` | `fr`, `ar` or `en`: the interface language used to query the store |
| `author_hash` | Pseudonymous author identifier (empty if unknown) |
| `rating` | Star rating, 1 to 5 |
| `review_text` | Text of the review |
| `thumbs_up` | Number of "helpful" votes |
| `app_version` | Version of the app used by the reviewer, `N/A` if unknown |
| `review_date` | Date and time of the review, `DD/MM/YYYY HH:MM:SS`, **local time (Africa/Algiers)** |
| `reply_text` | Public answer of the developer, empty if none |
| `reply_date` | Date and time of the answer, same format as `review_date`, empty if none |

## Collector version 2 (`v2/`)

- **Period:** reviews written from 2026-05-15 to 2026-11-30.
- **Format:** JSON Lines (one JSON object per line), UTF-8. To read a file with pandas: `pd.read_json("file.jsonl", lines=True)`.
- **One file per month** (month of the review), all apps together.

Example (one line, indented here for reading):

```json
{
  "id": "…",
  "app": {"package": "dz.poste.eccp", "bucket": "ar"},
  "author": "3f9c0a1b2c3d4e5f",
  "stars": 1,
  "text": "…",
  "likes": 0,
  "version": "4.0.2",
  "created_at": 1765432100,
  "developer_reply": {"text": "…", "replied_at": 1765450000},
  "scraped_at": "2026-12-18T09:12:44Z"
}
```

| Field | Meaning |
|---|---|
| `id` | Google Play review identifier |
| `app.package` / `app.bucket` | Package ID / interface language used to query the store (`fr`, `ar`, `en`) |
| `author` | Pseudonymous author identifier, `null` if unknown |
| `stars` | Star rating, 1 to 5 |
| `text` | Text of the review |
| `likes` | Number of "helpful" votes |
| `version` | Version of the app used by the reviewer, `null` if unknown |
| `created_at` | Time of the review, **Unix timestamp in seconds (UTC)** |
| `developer_reply` | `null` if no answer, otherwise the text and time (Unix seconds, UTC) of the answer |
| `scraped_at` | Time of collection, ISO 8601, UTC |

## Known issues (notes of the intern)

1. **The two periods overlap** (2026-05-15 to 2026-06-30): those reviews are in both `v1` and `v2`.
2. **The v2 collector was run twice on some days**, so some lines of `v2` appear twice.
3. **`lang_bucket` / `bucket` is not the language of the text.** It is the language of the store interface used for the query. A review in the `fr` bucket is often written in Arabic script, in Darija, or in English.
4. **The author identifier is weak.** It is derived from the reviewer's display name, which is not unique (two people can have the same name). Reviewers that Google shows as anonymous have no identifier. Do not use it for more than rough "distinct authors" counts.
5. **Reviews can change.** An author can edit a review (text, rating) or delete it after collection. The archive shows each review as it was on the collection day.
6. **Google Play publishes reviews with a delay of about 24 hours.** A review written today is only visible tomorrow, so the most recent day you collect is always incomplete.
7. **Some apps have very few reviews.** Statistics on small samples must be flagged.

## Volumes

| Sector | App | Package | v1 rows | v2 rows | Distinct reviews |
|---|---|---|---:|---:|---:|
| TEL | Djezzy | `com.djezzy.internet` | 3,862 | 2,256 | 5,673 |
| TEL | My Ooredoo Algeria | `com.algeria.selfcare.app.android` | 8,462 | 4,810 | 12,554 |
| TEL | MobilisCare | `dz.mobilis.mcare` | 0 | 634 | 634 |
| TEL | MY IDOOM | `com.at.dz` | 1,886 | 197 | 2,032 |
| PST | BaridiMob | `ru.bpc.mobilebank.bpc` | 11,204 | 3,705 | 14,056 |
| PST | ECCP - Algérie Poste | `dz.poste.eccp` | 1,418 | 419 | 1,737 |
| PST | MOBILE CPA | `com.beyn.sela.cpa` | 121 | 56 | 162 |
| PST | MyBADR | `com.ofss.mybadr` | 122 | 43 | 157 |
| MOB | Yassir - Services à la demande | `com.yatechnologies.yassir_rider` | 11,922 | 1,798 | 13,425 |
| MOB | temtem | `com.temtemone` | 1,010 | 133 | 1,114 |
| MOB | MAHATATI | `com.sogral.mobile` | 1,765 | 665 | 2,234 |
| MOB | Air Algérie | `com.amadeus.merci.ah` | 827 | 58 | 868 |
| COM | Ouedkniss | `com.ouedkniss.ouedkniss` | 253 | 90 | 333 |
| COM | Swiga - سويقة | `com.swiga.swiga` | 1,488 | 79 | 1,550 |
| COM | شارجيلي - Chargily | `app.chargily.dz` | 742 | 241 | 906 |
| COM | Naftal khadamat | `com.naftal.apps.naftalkhadamat` | 2,918 | 542 | 3,276 |
| PUB | PROGRES WebEtu | `app.progres.webetu` | 6,233 | 1,180 | 7,112 |
| PUB | RetraiteDZ | `dz.cnr.cnr` | 1,638 | 1,309 | 2,550 |
| PUB | EL HANAA | `dz.cnas.mobile_elhanaa` | 978 | 249 | 1,186 |
| PUB | MiyahiMob مياهي موب | `com.ade.adese` | 213 | 127 | 297 |
| **Total** | | | **57,062** | **18,591** | **71,856** |

"Distinct reviews" counts each review once, after removing the overlap and the duplicated lines.

## Rules of use

- Academic use only, within the Business Intelligence course. Do not republish this data.
- User names and profile pictures were **not** kept. Do not try to identify the authors of the reviews.
- If you quote a review in your report, quote it without any information about its author.

## About this dataset

All reviews are real public reviews collected from Google Play by the instructor in December 2026, through the `google-play-scraper` package. The story of the intern and of the two collector versions is a teaching scenario: the instructor wrote the same reviews in two formats, with an overlap and some repeated lines, so that you practise integrating heterogeneous sources. No review text, rating, date or answer was modified.
