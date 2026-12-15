"""楽天市場商品検索APIの小さなクライアント。ネットワーク処理はここに隔離する。"""
from __future__ import annotations

import time
import urllib.error
import urllib.parse
import urllib.request
import json

ENDPOINT = "https://openapi.rakuten.co.jp/ichibams/api/IchibaItem/Search/20260701"


class RakutenApiError(RuntimeError):
    pass


class RakutenStockClient:
    def __init__(self, application_id, access_key, affiliate_id=None, *, min_interval=1.5, retries=3, opener=None, clock=None):
        self.application_id = application_id
        self.access_key = access_key
        self.affiliate_id = affiliate_id
        self.min_interval = min_interval
        self.retries = retries
        self.opener = opener or urllib.request.urlopen
        self.clock = clock or time.monotonic
        self._last_request = None

    def _wait(self):
        if self._last_request is not None:
            remaining = self.min_interval - (self.clock() - self._last_request)
            if remaining > 0:
                time.sleep(remaining)
        self._last_request = self.clock()

    def search(self, *, item_code=None, jan=None, keyword=None):
        query = item_code or jan or keyword
        if not query:
            return {"status": "unknown", "reason": "no_search_key"}
        params = {
            "format": "json", "formatVersion": "2", "applicationId": self.application_id,
            "accessKey": self.access_key, "availability": "1", "hits": "30",
        }
        if self.affiliate_id:
            params["affiliateId"] = self.affiliate_id
        if item_code:
            params["itemCode"] = item_code
        elif jan:
            params["jan"] = jan
        else:
            params["keyword"] = keyword
        request = urllib.request.Request(f"{ENDPOINT}?{urllib.parse.urlencode(params)}", headers={"User-Agent": "gunpla-video-generator/1.0"})
        last_error = None
        for attempt in range(self.retries):
            try:
                self._wait()
                with self.opener(request, timeout=30) as response:
                    if response.status != 200:
                        raise RakutenApiError(f"HTTP {response.status}")
                    payload = json.loads(response.read().decode("utf-8"))
                items = payload.get("Items", [])
                if items and isinstance(items[0], dict) and "Item" in items[0]:
                    items = [entry["Item"] for entry in items]
                return {"status": "available" if items else "unavailable", "items": items, "query": query}
            except (OSError, urllib.error.HTTPError, urllib.error.URLError, ValueError, RakutenApiError) as exc:
                last_error = str(exc)
                if attempt + 1 < self.retries:
                    time.sleep(2 ** attempt)
        return {"status": "unknown", "reason": last_error or "api_error", "query": query}


def first_item(result):
    items = result.get("items") or []
    return items[0] if items else None

