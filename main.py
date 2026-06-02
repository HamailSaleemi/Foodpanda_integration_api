import sys
import traceback

from config import (
    DRY_RUN,
    FOODPANDA_CHAIN_ID,
    FOODPANDA_CLIENT_ID,
    FOODPANDA_CLIENT_SECRET,
    FOODPANDA_VENDOR_ID,
    LOCAL_API_BASE_URL,
    LOCAL_PASSWORD,
    LOCAL_USERNAME,
    OUTPUT_EXCEL_FILE,
    PROCESS_DATE,
)
from foodpanda_client import FoodPanda
from purchase_to_foodpanda_processor import PurchaseToFoodPandaProcessor
from saleemi_api_client import SaleemiApiClient


def main() -> None:
    if FOODPANDA_CLIENT_SECRET == "PASTE_YOUR_FOODPANDA_CLIENT_SECRET_HERE" and not DRY_RUN:
        raise Exception("Please paste your FoodPanda client secret in config.py before live update.")

    saleemi_api = SaleemiApiClient(
        base_url=LOCAL_API_BASE_URL,
        username=LOCAL_USERNAME,
        password=LOCAL_PASSWORD,
    )

    foodpanda = FoodPanda(
        client_secret=FOODPANDA_CLIENT_SECRET,
        chain_id=FOODPANDA_CHAIN_ID,
        vendor_id=FOODPANDA_VENDOR_ID,
        client_id=FOODPANDA_CLIENT_ID,
    )

    processor = PurchaseToFoodPandaProcessor(
        saleemi_api=saleemi_api,
        foodpanda=foodpanda,
    )

    processor.process_date(PROCESS_DATE)
    processor.export_excel(OUTPUT_EXCEL_FILE)


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        print("MAIN ERROR:")
        print(e)
        traceback.print_exc()
        sys.exit(1)
