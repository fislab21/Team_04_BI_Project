import glob, json, os, time
import pandas as pd
from google import genai
from google.genai import types

MODEL = "gemini-3.5-flash-lite"     
BATCH = 100      
PAUSE = 5           
BASE = os.path.dirname(os.path.abspath(__file__))
INPUT_GLOB = os.path.join(BASE, "..", "data_collection_ETL", "data", "final", "final_reviews.csv")
OUT = os.path.join(BASE, "output", "ai_answers.csv")

LANGS  = {"darija_arabic", "darija_latin", "msa", "french", "english", "mixed", "unknown"}
SENTS  = {"negative", "neutral", "positive"}
COLS = ["review_id", "language", "sentiment", "topics", "model_name", "created_at"]
client = genai.Client(api_key=os.environ["GEMINI_API_KEY"])

TOPICS = {"login", "sms_code", "recharge_bundle", "network",
          "price_offers", "crash", "customer_service",
          "billing_invoice", "rewards_features",
          "general_praise", "general_complaint", "other"}

PROMPT = f"""You classify Algerian mobile-app reviews. Reviews may be in Darija (Arabic or Latin letters), Modern Standard Arabic, French or English.
For EACH review return: id, language, sentiment, topics.
- language: one of {sorted(LANGS)}
  darija_arabic = Algerian dialect in Arabic letters;
  darija_latin = Algerian dialect in Latin letters, often mixing French words (e.g. "ma tkhdemch", "l'application ma touverch walo", "service client ma yjawbouch");
  if Darija grammar or words appear (ma...ch, bzaf, walo, khdma), choose darija_latin even when many words are French;
  msa = Standard Arabic;
  mixed = clearly two languages;
  unknown = emoji only or unreadable.
- sentiment: one of {sorted(SENTS)}
- topics: list of 1 to 3 values from {sorted(TOPICS)}
  recharge_bundle = top-up and buying data bundles/offers (activation problems);
  billing_invoice = bills, invoices, balance taken by mistake, unexpected charges, unrequested credit/loan;
  network = only when the review mentions internet speed, signal or coverage; "does not work" alone is crash;
  rewards_features = loyalty/rewards/games inside the app (e.g. step counter, daily rewards, "Hez w Rabah");
  general_praise = positive review with no specific feature or problem named;
  general_complaint = negative review with no specific problem named;
  other = anything else, including meaningless text or just a brand name.
  Use a specific topic whenever the review mentions one; use general_praise / general_complaint only when no specific topic is named.
  Choose at most 3 topics, only the main ones.
  Never combine "other", "general_praise" or "general_complaint" with another topic.
Return ONLY a JSON array, one object per review, same ids. Example:
[{{"id":"A1","language":"darija_latin","sentiment":"negative","topics":["login"]}}]
Reviews:
"""
def valid(a):
    if not isinstance(a, dict):
        return False
    t = a.get("topics")
    return (a.get("language") in LANGS and a.get("sentiment") in SENTS
            and isinstance(t, list) and 1 <= len(t) <= 3
            and all(x in TOPICS for x in t)
            and not (len(t) > 1 and set(t) & {"other", "general_praise", "general_complaint"}))

def call_batch(rows):
    payload = json.dumps([{"id": str(r.review_id), "text": str(r.content)[:500]}
                          for r in rows], ensure_ascii=False)
    resp = client.models.generate_content(
        model=MODEL, contents=PROMPT + payload,
        config=types.GenerateContentConfig(response_mime_type="application/json",
                                           temperature=0))
    if not resp.text:
        raise ValueError("empty answer from Gemini")
        print(f"error (attempt {attempt+1}): {e}")
    return json.loads(resp.text)
def load_input():
    files = glob.glob(INPUT_GLOB)
    if not files:
        raise SystemExit("No CSV file found: check INPUT_GLOB")
    df = pd.concat([pd.read_csv(f, dtype=str) for f in files], ignore_index=True)
    df = df.rename(columns={"review_text": "content"})
    df = df[["review_id", "content"]].dropna()
    df = df[df.content.str.strip() != ""].drop_duplicates("review_id")
    return df

def main():
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    df = load_input()
    if os.path.exists(OUT) and os.path.getsize(OUT) > 0:
        done = pd.read_csv(OUT, dtype=str)
    else:
        done = pd.DataFrame(columns=COLS)
    todo = df[~df.review_id.isin(done.review_id)]
    print(f"Total: {len(df)} | Done: {len(done)} | ToDo: {len(todo)}")

    fails = 0
    for i in range(0, len(todo), BATCH):
        rows = list(todo.iloc[i:i + BATCH].itertuples())
        answers = None
        for attempt in range(3):
            try:
                answers = call_batch(rows)
                break
            except Exception as e:
                print(f"خطأ (محاولة {attempt+1}): {e}")
                time.sleep(60 * (attempt + 1))   

        if answers is None:     
            fails += 1
            if fails >= 8:                
                print("Stopped: quota or network. Run again later.")
                break
            if fails >= 3:            
                print("Server busy: waiting 5 minutes...")
                time.sleep(300)
            continue
        fails = 0                        
        ids = {str(r.review_id) for r in rows}
        good = [{"review_id": str(a["id"]), "language": a["language"],
                 "sentiment": a["sentiment"], "topics": "|".join(a["topics"]),
                 "model_name": MODEL,
                 "created_at": pd.Timestamp.now(tz="Africa/Algiers").isoformat()}
                for a in answers if valid(a) and str(a.get("id")) in ids]
        rejected = len(rows) - len(good)
        if good:
            done = pd.concat([done, pd.DataFrame(good)], ignore_index=True)
            done.drop_duplicates("review_id").to_csv(OUT, index=False)
        print(f"batch {i//BATCH+1}: Saved {len(good)} | Rejected {rejected}")
        time.sleep(PAUSE)

if __name__ == "__main__":
    main()