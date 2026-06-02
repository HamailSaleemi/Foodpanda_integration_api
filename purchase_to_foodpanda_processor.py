from datetime import datetime
from decimal import Decimal
from typing import Any, Dict, List

import pandas as pd

from config import (
    ACTIVATE_ITEM_ON_FOODPANDA,
    DRY_RUN,
    MIN_MARGIN_PERCENT,
    PROCESS_DATE,
    TARGET_MARGIN_PERCENT,
    USE_ALTERNATE_ONLY_WHEN_CUSTOMICODE_EMPTY,
)
from foodpanda_client import FoodPanda
from helpers import (
    calculate_margin_percent,
    calculate_saleprice_for_target_margin,
    normalize_barcode,
    safe_text,
    to_decimal,
)
from saleemi_api_client import SaleemiApiClient


class PurchaseToFoodPandaProcessor:
    def __init__(self, saleemi_api: SaleemiApiClient, foodpanda: FoodPanda):
        self.saleemi_api = saleemi_api
        self.foodpanda = foodpanda
        self.rows: List[Dict[str, Any]] = []
        self.success_rows: List[Dict[str, Any]] = []
        self.error_rows: List[Dict[str, Any]] = []
        self.seen_barcodes = set()

    def select_raw_barcode(self, item: Dict[str, Any]) -> str:
        customicode = safe_text(item.get("customicode"))
        alternatecustomicode = safe_text(item.get("alternatecustomicode"))

        if customicode:
            return customicode

        if USE_ALTERNATE_ONLY_WHEN_CUSTOMICODE_EMPTY and alternatecustomicode:
            return alternatecustomicode

        return customicode

    def process_date(self, process_date: str) -> None:
        print("Logging in local API...")
        self.saleemi_api.login()

        print(f"Fetching purchase detail for date: {process_date}")
        items = self.saleemi_api.get_purchase_detail(process_date)
        print(f"Total items received: {len(items)}")

        print("Logging in FoodPanda...")
        if not DRY_RUN:
            self.foodpanda.login()

        for index, item in enumerate(items, start=1):
            self.process_one_item(index, item)

    def process_one_item(self, index: int, item: Dict[str, Any]) -> None:
        base_row = {
            "row_no": index,
            "purinvcode": item.get("purinvcode"),
            "supplierName": item.get("supplierName"),
            "date": item.get("date"),
            "icode": item.get("icode"),
            "itemName": item.get("itemName"),
            "customicode_original": safe_text(item.get("customicode")),
            "alternatecustomicode": safe_text(item.get("alternatecustomicode")),
            "currqty": float(to_decimal(item.get("currqty"))),
            "purprice": float(to_decimal(item.get("purprice"))),
            "old_saleprice": float(to_decimal(item.get("saleprice"))),
            "barcode_14_digit": "",
            "barcode_was_padded": False,
            "old_margin_percent": 0.0,
            "new_saleprice": 0.0,
            "new_margin_percent": 0.0,
            "margin_action": "",
            "foodpanda_sku": "",
            "foodpanda_active": ACTIVATE_ITEM_ON_FOODPANDA,
            "foodpanda_job_id": "",
            "foodpanda_status_code": "",
            "status": "",
            "error": "",
        }

        try:
            raw_barcode = self.select_raw_barcode(item)
            barcode, barcode_was_padded = normalize_barcode(raw_barcode)

            base_row["barcode_14_digit"] = barcode
            base_row["barcode_was_padded"] = barcode_was_padded

            # Avoid duplicate FoodPanda calls for same barcode in same run.
            if barcode in self.seen_barcodes:
                base_row["status"] = "SKIPPED_DUPLICATE_BARCODE"
                base_row["margin_action"] = "Skipped because same barcode already processed in this run"
                self.rows.append(base_row)
                return

            self.seen_barcodes.add(barcode)

            purprice = to_decimal(item.get("purprice"))
            old_saleprice = to_decimal(item.get("saleprice"))

            if purprice <= 0:
                raise ValueError("PurPrice is zero or invalid.")

            if old_saleprice <= 0:
                old_saleprice = purprice

            old_margin = calculate_margin_percent(purprice, old_saleprice)

            if old_margin < MIN_MARGIN_PERCENT:
                new_saleprice = calculate_saleprice_for_target_margin(purprice, TARGET_MARGIN_PERCENT)
                margin_action = f"Margin below {MIN_MARGIN_PERCENT}%, price changed to target {TARGET_MARGIN_PERCENT}% margin"
            else:
                new_saleprice = old_saleprice
                margin_action = "Margin OK, current price kept"

            new_margin = calculate_margin_percent(purprice, new_saleprice)

            base_row["old_margin_percent"] = float(old_margin.quantize(Decimal("0.01")))
            base_row["new_saleprice"] = float(new_saleprice)
            base_row["new_margin_percent"] = float(new_margin.quantize(Decimal("0.01")))
            base_row["margin_action"] = margin_action

            if DRY_RUN:
                base_row["status"] = "DRY_RUN_OK"
                self.rows.append(base_row)
                self.success_rows.append(base_row.copy())
                print(f"{index}. DRY RUN OK: {barcode} -> {new_saleprice}")
                return

            sku, update_result = self.foodpanda.update_product_by_barcode(
                barcode=barcode,
                price=new_saleprice,
                active=ACTIVATE_ITEM_ON_FOODPANDA,
            )

            response_data = update_result.get("response", {})
            job_id = ""
            if isinstance(response_data, dict):
                job_id = safe_text(response_data.get("job_id"))

            base_row["foodpanda_sku"] = sku
            base_row["foodpanda_job_id"] = job_id
            base_row["foodpanda_status_code"] = update_result.get("status_code")
            base_row["status"] = "UPDATED"

            self.rows.append(base_row)
            self.success_rows.append(base_row.copy())
            print(
                f"{index}. UPDATED: barcode={barcode}, sku={sku}, "
                f"price={new_saleprice}, active={ACTIVATE_ITEM_ON_FOODPANDA}"
            )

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
        updated = len([r for r in self.rows if r.get("status") == "UPDATED"])
        dry_run_ok = len([r for r in self.rows if r.get("status") == "DRY_RUN_OK"])
        errors = len(self.error_rows)
        duplicates = len([r for r in self.rows if r.get("status") == "SKIPPED_DUPLICATE_BARCODE"])
        padded = len([r for r in self.rows if r.get("barcode_was_padded") is True])
        margin_adjusted = len([
            r for r in self.rows
            if str(r.get("margin_action", "")).startswith("Margin below")
        ])

        summary_df = pd.DataFrame([
            {"name": "process_date", "value": PROCESS_DATE},
            {"name": "dry_run", "value": DRY_RUN},
            {"name": "total_rows_in_excel", "value": total},
            {"name": "updated_count", "value": updated},
            {"name": "dry_run_ok_count", "value": dry_run_ok},
            {"name": "error_count", "value": errors},
            {"name": "duplicate_skipped_count", "value": duplicates},
            {"name": "barcode_padded_count", "value": padded},
            {"name": "margin_adjusted_count", "value": margin_adjusted},
            {"name": "created_at", "value": datetime.now().strftime("%Y-%m-%d %H:%M:%S")},
        ])

        with pd.ExcelWriter(output_file, engine="openpyxl") as writer:
            summary_df.to_excel(writer, sheet_name="Summary", index=False)
            all_df.to_excel(writer, sheet_name="All_Items", index=False)
            success_df.to_excel(writer, sheet_name="Updated", index=False)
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
