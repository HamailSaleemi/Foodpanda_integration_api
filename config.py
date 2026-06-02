from decimal import Decimal

# =========================================================
# LOCAL API CONFIGURATION
# =========================================================
LOCAL_API_BASE_URL = "http://192.168.10.51:8000"
LOCAL_USERNAME = "ssa"
LOCAL_PASSWORD = "4560"
PROCESS_DATE = "2026-06-01"

# =========================================================
# FOODPANDA CONFIGURATION
# =========================================================
# Paste your FoodPanda client secret here from your existing working file.
FOODPANDA_CLIENT_SECRET = "ih@6z=QA1Fw%Qd=S>7(-K!mgawxJ38XWfQ2u*iwkIHc)wFju"
FOODPANDA_CHAIN_ID = "18133576-bffb-446d-8888-decb4322ba47"
FOODPANDA_VENDOR_ID = "efp3"
FOODPANDA_CLIENT_ID = "testtoken-18133576-bffb-446d-8888-decb4322ba47"

# =========================================================
# PROCESSING RULES
# =========================================================
# Current margin formula = (SalePrice - PurPrice) / SalePrice * 100
MIN_MARGIN_PERCENT = Decimal("7")
TARGET_MARGIN_PERCENT = Decimal("9")

# True: 243.00 with 9% margin becomes 268 instead of 267.03.
# This keeps final margin safely >= 9%.
ROUND_PRICE_UP_TO_FULL_RUPEE = True

# False = actually update FoodPanda.
# True  = only create Excel, no FoodPanda update.
DRY_RUN = False

# Your instruction says activate the item.
ACTIVATE_ITEM_ON_FOODPANDA = True

# If customicode is empty, use alternatecustomicode.
USE_ALTERNATE_ONLY_WHEN_CUSTOMICODE_EMPTY = True

OUTPUT_EXCEL_FILE = f"foodpanda_update_result_{PROCESS_DATE}.xlsx"
REQUEST_TIMEOUT_SECONDS = 60
