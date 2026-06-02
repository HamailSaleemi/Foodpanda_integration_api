import sys
import traceback
from datetime import datetime
from decimal import Decimal
from typing import Any, Dict, List

import pandas as pd

from config import (
    DRY_RUN,
    FOODPANDA_CHAIN_ID,
    FOODPANDA_CLIENT_ID,
    FOODPANDA_CLIENT_SECRET,
    FOODPANDA_VENDOR_ID,
    LOCAL_API_BASE_URL,
    LOCAL_PASSWORD,
    LOCAL_USERNAME,
    PROCESS_DATE,
)
from foodpanda_client import FoodPanda
from helpers import normalize_barcode, safe_text, to_decimal
from saleemi_api_client import SaleemiApiClient


class UnactiveZeroStockProcessor:
    def __init__(self, saleemi_api: SaleemiApiClient, foodpanda: FoodPanda):
        self.saleemi_api = saleemi_api
        self.foodpanda = foodpanda
        self.rows: List[Dict[str, Any]] = []
        self.success_rows: List[Dict[str, Any]] = []
        self.error_rows: List[Dict[str, Any]] = []
        self.seen_barcodes = set()

    @staticmethod
    def get_item_value(item: Dict[str, Any], *keys: str) -> Any:
        """Read both PascalCase and lowercase API field names safely."""
        for key in keys:
            if key in item:
                return item.get(key)
        return None

    def select_raw_barcode(self, item: Dict[str, Any]) -> str:
        return safe_text(
            self.get_item_value(
                item,
                "CustomICode",
                "customicode",
                "barcode",
                "Barcode",
            )
        )

    def select_price_to_keep(self, item: Dict[str, Any]) -> Decimal:
        """
        FoodPanda update API body needs price also.
        For inactive update, we keep same local price: Rate first, then SalePrice.
        """
        rate = to_decimal(self.get_item_value(item, "Rate", "rate"))
        saleprice = to_decimal(self.get_item_value(item, "SalePrice", "saleprice"))

        if rate > 0:
            return rate

        if saleprice > 0:
            return saleprice

        raise ValueError("Rate/SalePrice is zero or invalid, cannot send FoodPanda update.")

    def process_date(self, process_date: str) -> None:
        from_datetime = f"{process_date} 00:00:00"
        to_datetime = f"{process_date} 23:59:59"
        self.process_range(from_datetime, to_datetime)

    def process_range(self, from_datetime: str, to_datetime: str) -> None:
        print("Logging in local API...")
        self.saleemi_api.login()

        print(f"Fetching zero stock sales from {from_datetime} to {to_datetime}")
        items = self.saleemi_api.get_zero_stock_sales(
            from_datetime=from_datetime,
            to_datetime=to_datetime,
        )
        print(f"Total zero stock items received: {len(items)}")

        print("Logging in FoodPanda...")
        if not DRY_RUN:
            self.foodpanda.login()

        for index, item in enumerate(items, start=1):
            self.process_one_item(index, item)

    def process_one_item(self, index: int, item: Dict[str, Any]) -> None:
        base_row = {
            "row_no": index,
            "icode": self.get_item_value(item, "ICode", "icode"),
            "itemName": safe_text(self.get_item_value(item, "Name", "name", "itemName")),
            "customicode_original": safe_text(self.get_item_value(item, "CustomICode", "customicode")),
            "sale_stock": float(to_decimal(self.get_item_value(item, "SaleStock", "salestock"))),
            "live_stock": float(to_decimal(self.get_item_value(item, "LiveStock", "livestock"))),
            "sale_price": float(to_decimal(self.get_item_value(item, "SalePrice", "saleprice"))),
            "unit_sales_tax": float(to_decimal(self.get_item_value(item, "UnitSalesTax", "unitsalestax"))),
            "rate": float(to_decimal(self.get_item_value(item, "Rate", "rate"))),
            "barcode_14_digit": "",
            "barcode_was_padded": False,
            "price_sent_to_foodpanda": 0.0,
            "foodpanda_sku": "",
            "foodpanda_active": False,
            "foodpanda_job_id": "",
            "foodpanda_status_code": "",
            "status": "",
            "error": "",
        }

        try:
            raw_barcode = self.select_raw_barcode(item)
            barcode, barcode_was_padded = normalize_barcode(raw_barcode)
            price_to_keep = self.select_price_to_keep(item)

            base_row["barcode_14_digit"] = barcode
            base_row["barcode_was_padded"] = barcode_was_padded
            base_row["price_sent_to_foodpanda"] = float(price_to_keep)

            # Avoid duplicate FoodPanda calls for same barcode in same run.
            if barcode in self.seen_barcodes:
                base_row["status"] = "SKIPPED_DUPLICATE_BARCODE"
                base_row["error"] = "Same barcode already processed in this run."
                self.rows.append(base_row)
                return

            self.seen_barcodes.add(barcode)

            if DRY_RUN:
                base_row["status"] = "DRY_RUN_OK"
                self.rows.append(base_row)
                self.success_rows.append(base_row.copy())
                print(f"{index}. DRY RUN OK: barcode={barcode}, active=False")
                return

            sku, update_result = self.foodpanda.update_product_by_barcode(
                barcode=barcode,
                price=price_to_keep,
                active=False,
            )

            response_data = update_result.get("response", {})
            job_id = ""
            if isinstance(response_data, dict):
                job_id = safe_text(response_data.get("job_id"))

            base_row["foodpanda_sku"] = sku
            base_row["foodpanda_job_id"] = job_id
            base_row["foodpanda_status_code"] = update_result.get("status_code")
            base_row["status"] = "UNACTIVED"

            self.rows.append(base_row)
            self.success_rows.append(base_row.copy())
            print(f"{index}. UNACTIVED: barcode={barcode}, sku={sku}, active=False")

        except Exception as ex:
            base_row["status"] = "ERROR"
            base_row["error"] = str(ex)
            self.rows.append(base_row)
            self.error_rows.append(base_row.copy())
            print(f"{index}. ERROR: {base_row.get('itemName')} -> {ex}")

    def export_excel(self, output_file: str) -> None:
        all_df = pd.DataFrame(self.rows)
        success_df = pd.DataFrame(self.success_rows)
        error_df = pd.DataFrame(self.error_rows)

        total = len(self.rows)
        unactived = len([r for r in self.rows if r.get("status") == "UNACTIVED"])
        dry_run_ok = len([r for r in self.rows if r.get("status") == "DRY_RUN_OK"])
        errors = len(self.error_rows)
        duplicates = len([r for r in self.rows if r.get("status") == "SKIPPED_DUPLICATE_BARCODE"])
        padded = len([r for r in self.rows if r.get("barcode_was_padded") is True])

        summary_df = pd.DataFrame([
            {"name": "process_date", "value": PROCESS_DATE},
            {"name": "dry_run", "value": DRY_RUN},
            {"name": "total_rows_in_excel", "value": total},
            {"name": "unactived_count", "value": unactived},
            {"name": "dry_run_ok_count", "value": dry_run_ok},
            {"name": "error_count", "value": errors},
            {"name": "duplicate_skipped_count", "value": duplicates},
            {"name": "barcode_padded_count", "value": padded},
            {"name": "created_at", "value": datetime.now().strftime("%Y-%m-%d %H:%M:%S")},
        ])

        with pd.ExcelWriter(output_file, engine="openpyxl") as writer:
            summary_df.to_excel(writer, sheet_name="Summary", index=False)
            all_df.to_excel(writer, sheet_name="All_Items", index=False)
            success_df.to_excel(writer, sheet_name="Unactived", index=False)
            error_df.to_excel(writer, sheet_name="Errors", index=False)

        self._auto_fit_excel_columns(output_file)
        print(f"Excel file created: {output_file}")

    @staticmethod
    def _auto_fit_excel_columns(output_file: str) -> None:
        from openpyxl import load_workbook

        wb = load_workbook(output_file)
        for ws in wb.worksheets:
            ws.freeze_panes = "A2"
            for col in ws.columns:
                max_length = 0
                col_letter = col[0].column_letter
                for cell in col:
                    value = "" if cell.value is None else str(cell.value)
                    max_length = max(max_length, len(value))
                ws.column_dimensions[col_letter].width = min(max_length + 2, 60)
        wb.save(output_file)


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

    processor = UnactiveZeroStockProcessor(
        saleemi_api=saleemi_api,
        foodpanda=foodpanda,
    )

    processor.process_date(PROCESS_DATE)
    output_excel_file = f"unactive_zero_stock_{PROCESS_DATE}.xlsx"
    processor.export_excel(output_excel_file)


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        print("UNACTIVE ZERO STOCK ERROR:")
        print(e)
        traceback.print_exc()
        sys.exit(1)
