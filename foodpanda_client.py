from decimal import Decimal
from typing import Any, Dict, List, Optional, Tuple

import requests

from config import REQUEST_TIMEOUT_SECONDS


class FoodPanda:
    def __init__(
        self,
        client_secret: str,
        chain_id: str,
        vendor_id: str,
        client_id: str,
    ):
        self.base_url = "https://foodpanda.partner.deliveryhero.io/v2"
        self.client_secret = client_secret
        self.chain_id = chain_id
        self.vendor_id = vendor_id
        self.client_id = client_id
        self.access_token: Optional[str] = None
        self.session = requests.Session()

    def login(self) -> str:
        url = f"{self.base_url}/oauth/token"

        headers = {
            "Content-Type": "application/x-www-form-urlencoded",
        }

        data = {
            "client_secret": self.client_secret,
            "grant_type": "client_credentials",
            "client_id": self.client_id,
        }

        response = self.session.post(
            url,
            headers=headers,
            data=data,
            timeout=REQUEST_TIMEOUT_SECONDS,
        )

        if response.status_code != 200:
            raise Exception(
                f"FoodPanda login failed. Status={response.status_code}, Response={response.text}"
            )

        result = response.json()
        access_token = result.get("access_token")

        if not access_token:
            raise Exception("FoodPanda login successful but access_token not found in response.")

        self.access_token = access_token
        return access_token

    def get_headers(self) -> Dict[str, str]:
        if not self.access_token:
            self.login()

        return {
            "Authorization": f"Bearer {self.access_token}",
            "Content-Type": "application/json",
        }

    def catalog_url(self) -> str:
        return f"{self.base_url}/chains/{self.chain_id}/vendors/{self.vendor_id}/catalog"

    def get_sku_by_barcode(self, barcode: str) -> str:
        response = self.session.get(
            self.catalog_url(),
            headers=self.get_headers(),
            params={"query_term": barcode},
            timeout=REQUEST_TIMEOUT_SECONDS,
        )

        # FoodPanda token expired / invalid, try once again.
        if response.status_code == 401:
            self.access_token = None
            response = self.session.get(
                self.catalog_url(),
                headers=self.get_headers(),
                params={"query_term": barcode},
                timeout=REQUEST_TIMEOUT_SECONDS,
            )

        if response.status_code != 200:
            raise Exception(
                f"FoodPanda SKU search failed for barcode {barcode}. "
                f"Status={response.status_code}, Response={response.text}"
            )

        result = response.json()

        products: List[Dict[str, Any]] = []
        if isinstance(result, dict):
            possible_products = result.get("products") or result.get("data") or result.get("items") or []
            if isinstance(possible_products, list):
                products = possible_products
        elif isinstance(result, list):
            products = result

        if not products:
            raise Exception(f"No product found in FoodPanda for barcode: {barcode}")

        # Prefer exact barcode match if the response contains barcode fields.
        for product in products:
            if self._product_contains_barcode(product, barcode):
                sku = product.get("sku")
                if sku:
                    return str(sku)

        first_product = products[0]
        sku = first_product.get("sku")
        if not sku:
            raise Exception(f"Product found but SKU not found for barcode {barcode}. Product={first_product}")

        return str(sku)

    @staticmethod
    def _product_contains_barcode(product: Dict[str, Any], barcode: str) -> bool:
        barcode_fields = [
            "barcode",
            "piece_barcode",
            "bar_code",
            "customicode",
            "ean",
            "gtin",
        ]

        for field in barcode_fields:
            value = product.get(field)
            if value is not None and str(value).strip() == barcode:
                return True

        barcodes = product.get("barcodes")
        if isinstance(barcodes, list):
            return barcode in [str(x).strip() for x in barcodes]

        return False

    def update_product_by_sku(self, sku: str, price: Decimal, active: bool = True) -> Dict[str, Any]:
        body = {
            "products": [
                {
                    "sku": sku,
                    "price": float(price),
                    "active": active,
                }
            ]
        }

        response = self.session.put(
            self.catalog_url(),
            headers=self.get_headers(),
            json=body,
            timeout=REQUEST_TIMEOUT_SECONDS,
        )

        # FoodPanda token expired / invalid, try once again.
        if response.status_code == 401:
            self.access_token = None
            response = self.session.put(
                self.catalog_url(),
                headers=self.get_headers(),
                json=body,
                timeout=REQUEST_TIMEOUT_SECONDS,
            )

        if response.status_code not in [200, 201, 202, 204]:
            raise Exception(
                f"FoodPanda update failed for SKU {sku}. "
                f"Status={response.status_code}, Response={response.text}, Body={body}"
            )

        try:
            response_json = response.json() if response.text else {}
        except Exception:
            response_json = {"raw_response": response.text}

        return {
            "status_code": response.status_code,
            "response": response_json,
            "request_body": body,
        }

    def update_product_by_barcode(self, barcode: str, price: Decimal, active: bool = True) -> Tuple[str, Dict[str, Any]]:
        sku = self.get_sku_by_barcode(barcode)
        result = self.update_product_by_sku(sku=sku, price=price, active=active)
        return sku, result
