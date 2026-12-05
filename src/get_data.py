"""Download IBM's public Telco Customer Churn dataset (7,043 customers)."""
import urllib.request

from common import DATA, DATA_URL

if __name__ == "__main__":
    DATA.parent.mkdir(exist_ok=True)
    urllib.request.urlretrieve(DATA_URL, DATA)
    print(f"saved {DATA}")
