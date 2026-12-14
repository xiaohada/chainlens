"""Live evidence collection from Stellar Horizon + the issuer domain.

Network calls are isolated here so the scoring engine stays pure and testable.
All endpoints are public; no API key, no secret, no authenticated call.
"""

from __future__ import annotations

import re
import time
from typing import Any

import requests

from .models import (
    AssetRef,
    Adoption,
    Evidence,
    IssuerControls,
    Liquidity,
    StellarToml,
)

HORIZON = {
    "mainnet": "https://horizon.stellar.org",
    "testnet": "https://horizon-testnet.stellar.org",
}

TOML_ACCOUNTS_RE = re.compile(r'"(G[A-Z2-7]{55})"')


class Collector:
    def __init__(self, network: str = "mainnet", timeout: int = 20, retries: int = 2):
        if network not in HORIZON:
            raise ValueError(f"unknown network {network!r}; choose mainnet or testnet")
        self.network = network
        self.horizon = HORIZON[network]
        self.timeout = timeout
        self.retries = retries
        self.session = requests.Session()
        self.session.headers["User-Agent"] = "chainlens/1.0 (+hackathon verifier)"

    def _get(self, url: str, **params: Any) -> requests.Response | None:
        last: Exception | None = None
        for attempt in range(self.retries + 1):
            try:
                r = self.session.get(url, params=params or None, timeout=self.timeout)
                # Only transient failures (429 / 5xx) are worth retrying.
                # A 404 is normal here (no orderbook) and a 400 is a bad query.
                if r.status_code == 429 or r.status_code >= 500:
                    last = RuntimeError(f"HTTP {r.status_code}")
                else:
                    return r
            except Exception as exc:  # noqa: BLE001 - network errors vary widely
                last = exc
            if attempt < self.retries:
                time.sleep(0.8 * (attempt + 1))
        return None

    def collect(self, ref: AssetRef) -> Evidence:
        controls = IssuerControls()
        adoption = Adoption()
        found = False

        rec = self._asset_record(ref)
        if rec:
            found = True
            accounts = rec.get("accounts") or {}
            adoption = Adoption(
                authorized_accounts=int(accounts.get("authorized", 0) or 0),
                unauthorized_accounts=int(accounts.get("unauthorized", 0) or 0),
                authorized_to_maintain_liabilities=int(
                    accounts.get("authorized_to_maintain_liabilities", 0) or 0
                ),
            )
            flags = rec.get("flags") or {}
            controls = IssuerControls(
                auth_required=bool(flags.get("auth_required")),
                auth_revocable=bool(flags.get("auth_revocable")),
                auth_immutable=bool(flags.get("auth_immutable")),
                auth_clawback_enabled=bool(flags.get("auth_clawback_enabled")),
            )

        home_domain = self._home_domain(ref.issuer)
        toml = self._stellar_toml(home_domain, ref) if home_domain else StellarToml()

        return Evidence(
            ref=ref,
            controls=controls,
            toml=toml,
            adoption=adoption,
            liquidity=self._orderbook(ref),
            asset_record_found=found,
        )

    def _asset_record(self, ref: AssetRef) -> dict[str, Any] | None:
        r = self._get(
            f"{self.horizon}/assets",
            asset_code=ref.code,
            asset_issuer=ref.issuer,
            limit=1,
        )
        if r is None or r.status_code != 200:
            return None
        records = r.json().get("_embedded", {}).get("records", [])
        return records[0] if records else None

    def _home_domain(self, issuer: str) -> str:
        r = self._get(f"{self.horizon}/accounts/{issuer}")
        if r is None or r.status_code != 200:
            return ""
        try:
            return str(r.json().get("home_domain", "") or "")
        except ValueError:
            return ""

    def _stellar_toml(self, home_domain: str, ref: AssetRef) -> StellarToml:
        # Only https, and reject anything that is not a bare hostname.
        domain = home_domain.strip().lower()
        if not re.fullmatch(r"[a-z0-9.-]+\.[a-z]{2,}", domain):
            return StellarToml(home_domain=home_domain)

        r = self._get(f"https://{domain}/.well-known/stellar.toml")
        if r is None or r.status_code != 200:
            return StellarToml(home_domain=home_domain)

        text = r.text
        accounts = set(TOML_ACCOUNTS_RE.findall(text))

        def value(key: str) -> str:
            m = re.search(
                rf'^\s*{re.escape(key)}\s*=\s*"([^"]*)"', text, re.MULTILINE | re.IGNORECASE
            )
            return m.group(1) if m else ""

        # Look for our asset inside [[CURRENCIES]] blocks.
        asset_declared = False
        for block in re.findall(r"\[\[CURRENCIES\]\](.*?)(?=\n\[|\Z)", text, re.DOTALL):
            code = re.search(r'^\s*code\s*=\s*"([^"]+)"', block, re.MULTILINE | re.IGNORECASE)
            issuer = re.search(r'^\s*issuer\s*=\s*"([^"]+)"', block, re.MULTILINE | re.IGNORECASE)
            if code and issuer and code.group(1) == ref.code and issuer.group(1) == ref.issuer:
                asset_declared = True
                break

        anchored = False
        anchor_type = ""
        for block in re.findall(r"\[\[CURRENCIES\]\](.*?)(?=\n\[|\Z)", text, re.DOTALL):
            code = re.search(r'^\s*code\s*=\s*"([^"]+)"', block, re.MULTILINE | re.IGNORECASE)
            if not code or code.group(1) != ref.code:
                continue
            flag = re.search(r"^\s*is_asset_anchored\s*=\s*true", block, re.MULTILINE | re.IGNORECASE)
            anchored = bool(flag)
            m = re.search(r'^\s*anchor_asset_type\s*=\s*"([^"]+)"', block, re.MULTILINE | re.IGNORECASE)
            anchor_type = m.group(1) if m else ""
            break

        return StellarToml(
            reachable=True,
            home_domain=home_domain,
            org_name=value("ORG_NAME"),
            org_url=value("ORG_URL"),
            asset_declared=asset_declared,
            issuer_in_accounts=ref.issuer in accounts,
            anchored=anchored,
            anchor_asset_type=anchor_type,
        )

    def _orderbook(self, ref: AssetRef) -> Liquidity:
        atype = "credit_alphanum4" if len(ref.code) <= 4 else "credit_alphanum12"
        r = self._get(
            f"{self.horizon}/orderbook",
            selling_asset_type=atype,
            selling_asset_code=ref.code,
            selling_asset_issuer=ref.issuer,
            buying_asset_type="native",
            limit=20,
        )
        bids: list = []
        asks: list = []
        if r is not None and r.status_code == 200:
            try:
                data = r.json()
                bids, asks = data.get("bids", []), data.get("asks", [])
            except ValueError:
                pass

        # Many stablecoins have no direct XLM book but do trade (e.g. USDC/EURC).
        # Recent trades are valid liquidity evidence, so count them too.
        trade_count = self._recent_trades(ref, atype)
        return Liquidity(
            orderbook_exists=bool(bids or asks),
            bid_count=len(bids),
            ask_count=len(asks),
            best_bid=bids[0].get("price", "") if bids else "",
            best_ask=asks[0].get("price", "") if asks else "",
            trades_observed=trade_count,
        )

    def _recent_trades(self, ref: AssetRef, atype: str) -> int:
        r = self._get(
            f"{self.horizon}/trades",
            base_asset_type=atype,
            base_asset_code=ref.code,
            base_asset_issuer=ref.issuer,
            counter_asset_type="native",
            limit=20,
            order="desc",
        )
        if r is None or r.status_code != 200:
            return 0
        try:
            return len(r.json().get("_embedded", {}).get("records", []))
        except ValueError:
            return 0
