from typing import Any, Dict, List, Optional

import requests

from config import REQUEST_TIMEOUT_SECONDS
from helpers import safe_text


class SaleemiApiClient:
    def __init__(self, base_url: str, username: str, password: str):
        self.base_url = base_url.rstrip("/")
        self.username = username
        self.password = password
        self.token: Optional[str] = None
        self.session = requests.Session()

    def login(self) -> str:
        url = f"{self.base_url}/api/login"

        body = {
            "username": self.username,
            "password": self.password,
        }

        response = self.session.post(
            url,
            json=body,
            headers={"Content-Type": "application/json"},
            timeout=REQUEST_TIMEOUT_SECONDS,
        )

        if response.status_code != 200:
            raise Exception(
                f"Local API login failed. Status={response.status_code}, Response={response.text}"
            )

        result = response.json()

        if safe_text(result.get("status")).lower() != "success":
            raise Exception(f"Local API login returned non-success response: {result}")

        token = result.get("token")
        if not token:
            raise Exception("Local API login successful but token was not found in response.")

        self.token = token
        return token

    def get_headers(self) -> Dict[str, str]:
        if not self.token:
            self.login()

        return {
            "Authorization": f"Bearer {self.token}",
            "Content-Type": "application/json",
        }

    def get_purchase_detail(self, process_date: str) -> List[Dict[str, Any]]:
        url = f"{self.base_url}/api/purchase/detail"
        params = {"date": process_date}

        response = self.session.get(
            url,
            headers=self.get_headers(),
            params=params,
            timeout=REQUEST_TIMEOUT_SECONDS,
        )

        # Token expired / invalid, try once again.
        if response.status_code == 401:
            self.token = None
            response = self.session.get(
                url,
                headers=self.get_headers(),
                params=params,
                timeout=REQUEST_TIMEOUT_SECONDS,
            )

        if response.status_code != 200:
            raise Exception(
                f"Purchase detail API failed. Status={response.status_code}, Response={response.text}"
            )

        result = response.json()

        if safe_text(result.get("status")).lower() != "success":
            raise Exception(f"Purchase detail API returned non-success response: {result}")

        data = result.get("data", [])
        if not isinstance(data, list):
            raise Exception("Purchase detail response data is not a list.")

        return data

    def get_zero_stock_sales(self, from_datetime: str, to_datetime: str) -> List[Dict[str, Any]]:
        """
        Calls local API:
            /api/sales/zerostock?from=YYYY-MM-DD 00:00:00&to=YYYY-MM-DD 23:59:59

        Expected response:
            {
                "status": "success",
                "fromDate": "2026-05-26",
                "toDate": "2026-05-26",
                "items": [...]
            }
        """
        url = f"{self.base_url}/api/sales/zerostock"
        params = {
            "from": from_datetime,
            "to": to_datetime,
        }

        response = self.session.get(
            url,
            headers=self.get_headers(),
            params=params,
            timeout=REQUEST_TIMEOUT_SECONDS,
        )

        # Token expired / invalid, try once again.
        if response.status_code == 401:
            self.token = None
            response = self.session.get(
                url,
                headers=self.get_headers(),
                params=params,
                timeout=REQUEST_TIMEOUT_SECONDS,
            )

        if response.status_code != 200:
            raise Exception(
                f"Zero stock sales API failed. Status={response.status_code}, Response={response.text}"
            )

        result = response.json()

        if safe_text(result.get("status")).lower() != "success":
            raise Exception(f"Zero stock sales API returned non-success response: {result}")

        items = result.get("items", [])
        if not isinstance(items, list):
            raise Exception("Zero stock sales response items is not a list.")

        return items
