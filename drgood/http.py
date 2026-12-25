# Copyright 2026 SynapGarden
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

"""HTTP helpers with retries. Uses requests so the same code runs on every OS."""

from __future__ import annotations

import time
from typing import Any

import requests

from drgood.guardrails import raise_if_provider_blocked

USER_AGENT = "DrGoodHarness/0.2 (research; https://github.com/SynapGarden/Dr.-Good)"
RETRY_STATUSES = {429, 500, 502, 503, 504}


def session() -> requests.Session:
    s = requests.Session()
    s.headers.update({"User-Agent": USER_AGENT, "Accept": "application/json"})
    return s


def request(
    sess: requests.Session,
    method: str,
    url: str,
    *,
    retries: int = 4,
    timeout: int = 90,
    **kwargs: Any,
) -> requests.Response:
    last_error: Exception | None = None
    for attempt in range(retries + 1):
        try:
            response = sess.request(method, url, timeout=timeout, **kwargs)
        except requests.RequestException as exc:
            last_error = exc
            if attempt == retries:
                raise
            time.sleep(min(2 ** attempt, 16))
            continue
        raise_if_provider_blocked(response.status_code, getattr(response, "text", "") or "")
        if response.status_code in RETRY_STATUSES and attempt < retries:
            time.sleep(min(2 ** attempt, 16))
            continue
        return response
    if last_error:
        raise last_error
    raise RuntimeError(f"request failed: {method} {url}")


def get_json(sess: requests.Session, url: str, **kwargs: Any) -> Any:
    response = request(sess, "GET", url, **kwargs)
    response.raise_for_status()
    return response.json()
