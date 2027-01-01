"""Pure-HTTP Sonnen Cloud client (OAuth 2.0 PKCE + JSON:API statistics CSV export).

Replicates the exact flow used by https://my.sonnen.de without requiring a headless browser:
1. GET  https://account.sonnen.de/oauth/authorize (PKCE S256) -> /users/sign_in Rails form
2. POST https://account.sonnen.de/users/sign_in (CSRF authenticity_token + email/password)
3. POST https://account.sonnen.de/oauth/token (authorization_code + code_verifier) -> Bearer token
4. GET  https://my-api.sonnen.de/v1/users/me -> user UUID
5. GET  https://my-api.sonnen.de/v1/users/{user_id}/sites -> site UUID
6. GET  https://my-api.sonnen.de/v2/sites/{site_id}/statistics.csv -> hourly CSV export
"""

import base64
import csv
import hashlib
import io
import logging
import math
import os
import secrets
import tempfile
import time
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone, tzinfo
from html.parser import HTMLParser
from typing import Callable, Dict, Optional, Sequence, Tuple
from urllib.parse import parse_qs, urljoin, urlparse
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import requests

logger = logging.getLogger(__name__)

DEFAULT_ACCOUNT_BASE_URL = "https://account.sonnen.de"
DEFAULT_API_BASE_URL = "https://my-api.sonnen.de"
DEFAULT_OAUTH_CLIENT_ID = "a80a9abfd8c2847370340c96a04d2af7c691cce4c7cac58d8e12012f5da9280c"
DEFAULT_REDIRECT_URI = "https://my.sonnen.de/"
DEFAULT_EXPORT_FIELDS: Tuple[str, ...] = (
    "produced_energy",
    "consumed_energy",
    "battery_charged_energy",
    "battery_discharged_energy",
    "grid_feedin_energy",
    "grid_purchase_energy",
)
REQUIRED_CSV_COLUMNS: Tuple[str, ...] = (
    "timestamp",
    *DEFAULT_EXPORT_FIELDS,
)
RETRYABLE_STATUS_CODES = frozenset({429, 500, 502, 503, 504})
MAX_LOGIN_REDIRECTS = 10


class SonnenCloudError(RuntimeError):
    """Base error for Sonnen Cloud retrieval failures."""


class SonnenAuthError(SonnenCloudError):
    """Authentication or authorization failure against Sonnen Cloud."""


class SonnenValidationError(SonnenCloudError):
    """Downloaded CSV failed schema or data-integrity validation."""


@dataclass(frozen=True)
class SonnenCloudConfig:
    """Runtime configuration for SonnenCloudClient."""

    email: str
    password: str
    site_id: Optional[str] = None
    account_base_url: str = DEFAULT_ACCOUNT_BASE_URL
    api_base_url: str = DEFAULT_API_BASE_URL
    client_id: str = DEFAULT_OAUTH_CLIENT_ID
    redirect_uri: str = DEFAULT_REDIRECT_URI
    timeout_seconds: float = 30.0
    max_retries: int = 3
    backoff_base_seconds: float = 1.0
    timezone_name: str = "Europe/Stockholm"


@dataclass(frozen=True)
class DownloadResult:
    """Metadata describing a successfully downloaded and validated hourly CSV."""

    output_path: str
    site_id: str
    start_at: str
    end_at: str
    row_count: int
    first_timestamp: str
    last_timestamp: str
    bytes_written: int


class _StockholmFallbackTZ(tzinfo):
    """Minimal CET/CEST tzinfo fallback when system tzdata is unavailable (e.g. Windows)."""

    @staticmethod
    def _last_sunday(year: int, month: int) -> datetime:
        last_day = datetime(year, month, 31, 1, 0)
        return last_day - timedelta(days=(last_day.weekday() + 1) % 7)

    def _is_dst(self, dt: Optional[datetime]) -> bool:
        if dt is None:
            return False
        naive = dt.replace(tzinfo=None)
        # Convert offset-aware checks conservatively in wall time boundaries
        dst_start = self._last_sunday(naive.year, 3) + timedelta(hours=1)
        dst_end = self._last_sunday(naive.year, 10) + timedelta(hours=2)
        return dst_start <= naive < dst_end

    def utcoffset(self, dt: Optional[datetime]) -> timedelta:
        return timedelta(hours=2 if self._is_dst(dt) else 1)

    def dst(self, dt: Optional[datetime]) -> timedelta:
        return timedelta(hours=1 if self._is_dst(dt) else 0)

    def tzname(self, dt: Optional[datetime]) -> str:
        return "CEST" if self._is_dst(dt) else "CET"


def get_local_timezone(timezone_name: str = "Europe/Stockholm") -> tzinfo:
    """Resolve named IANA timezone with a CET/CEST fallback for Europe/Stockholm."""
    try:
        return ZoneInfo(timezone_name)
    except ZoneInfoNotFoundError:
        if timezone_name == "Europe/Stockholm":
            return _StockholmFallbackTZ()
        return timezone.utc


def compute_export_window(
    reference_date: Optional[date] = None,
    days: int = 30,
    timezone_name: str = "Europe/Stockholm",
) -> Tuple[datetime, datetime]:
    """Return UTC `(start_at, end_at)` aligned to local midnight for a rolling day window."""
    if days < 1:
        raise ValueError("days must be at least 1")
    tz = get_local_timezone(timezone_name)
    end_date = reference_date or datetime.now(tz).date()
    start_date = end_date - timedelta(days=days)
    start_local = datetime(start_date.year, start_date.month, start_date.day, 0, 0, 0, tzinfo=tz)
    end_local = datetime(end_date.year, end_date.month, end_date.day, 0, 0, 0, tzinfo=tz)
    return start_local.astimezone(timezone.utc), end_local.astimezone(timezone.utc)


def format_utc_millis(dt: datetime) -> str:
    """Format a datetime as UTC ISO-8601 with millisecond precision (`...Z`)."""
    utc_dt = dt.astimezone(timezone.utc) if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)
    return utc_dt.strftime("%Y-%m-%dT%H:%M:%S.000Z")


def generate_pkce_pair() -> Tuple[str, str]:
    """Generate an RFC 7636 PKCE `(code_verifier, code_challenge)` pair using S256."""
    verifier = secrets.token_urlsafe(48)
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    challenge = base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")
    return verifier, challenge


class _CSRFTokenParser(HTMLParser):
    """Extract Rails authenticity_token from login form input or csrf-token meta tag."""

    def __init__(self) -> None:
        super().__init__()
        self.form_token: Optional[str] = None
        self.meta_token: Optional[str] = None

    def handle_starttag(self, tag: str, attrs: Sequence[Tuple[str, Optional[str]]]) -> None:
        attr_map = {k.lower(): (v or "") for k, v in attrs}
        if tag.lower() == "input" and attr_map.get("name") == "authenticity_token" and not self.form_token:
            token = attr_map.get("value", "").strip()
            if token:
                self.form_token = token
        elif tag.lower() == "meta" and attr_map.get("name") == "csrf-token" and not self.meta_token:
            token = attr_map.get("content", "").strip()
            if token:
                self.meta_token = token


def extract_authenticity_token(html: str) -> str:
    """Extract Rails CSRF authenticity_token from the sonnenID sign-in HTML page."""
    parser = _CSRFTokenParser()
    parser.feed(html)
    token = parser.form_token or parser.meta_token
    if not token:
        raise SonnenAuthError("Could not find Rails authenticity_token on Sonnen sign-in page.")
    return token


def _parse_finite_float(raw_val: str, field: str, row_number: int) -> None:
    """Validate that a CSV field holds a finite floating-point number."""
    try:
        num = float(raw_val)
    except ValueError as exc:
        raise SonnenValidationError(f"Row {row_number}: invalid numeric value for '{field}'.") from exc
    if not math.isfinite(num):
        raise SonnenValidationError(f"Row {row_number}: non-finite value for '{field}'.")


def _validate_csv_row(row: Dict[str, Optional[str]], row_number: int) -> str:
    """Validate a single Sonnen hourly CSV row and return its timestamp string."""
    ts_raw = (row.get("timestamp") or "").strip()
    if not ts_raw:
        raise SonnenValidationError(f"Row {row_number}: missing timestamp value.")
    try:
        datetime.fromisoformat(ts_raw.replace("Z", "+00:00"))
    except ValueError as exc:
        raise SonnenValidationError(f"Row {row_number}: invalid ISO timestamp '{ts_raw}'.") from exc

    if "measurements_count" in row:
        count_raw = (row.get("measurements_count") or "").strip()
        if count_raw:
            try:
                count = int(count_raw)
            except ValueError as exc:
                raise SonnenValidationError(f"Row {row_number}: invalid measurements_count '{count_raw}'.") from exc
            if count < 0:
                raise SonnenValidationError(f"Row {row_number}: negative measurements_count '{count}'.")

    for field in DEFAULT_EXPORT_FIELDS:
        _parse_finite_float((row.get(field) or "").strip(), field, row_number)

    return ts_raw


def validate_sonnen_hourly_csv(csv_text: str) -> Tuple[int, str, str]:
    """Validate Sonnen hourly CSV text and return `(row_count, first_timestamp, last_timestamp)`."""
    cleaned = csv_text.lstrip("\ufeff")
    if not cleaned.strip():
        raise SonnenValidationError("Downloaded CSV response is empty.")

    reader = csv.DictReader(io.StringIO(cleaned))
    fieldnames = reader.fieldnames or []
    missing = [col for col in REQUIRED_CSV_COLUMNS if col not in fieldnames]
    if missing:
        raise SonnenValidationError(
            f"Downloaded CSV missing required columns: {missing} (found headers: {fieldnames})"
        )

    row_count = 0
    first_ts = ""
    last_ts = ""
    for row_number, row in enumerate(reader, start=2):
        ts_raw = _validate_csv_row(row, row_number)
        if row_count == 0:
            first_ts = ts_raw
        last_ts = ts_raw
        row_count += 1

    if row_count == 0:
        raise SonnenValidationError("Downloaded CSV contains headers but zero data rows.")

    return row_count, first_ts, last_ts


def _write_file_atomically(target_path: str, content: str) -> int:
    """Write UTF-8 text atomically via a sibling temp file, fsync, and os.replace."""
    target_dir = os.path.dirname(os.path.abspath(target_path))
    os.makedirs(target_dir, exist_ok=True)
    encoded = content.encode("utf-8")
    tmp_path: Optional[str] = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="wb",
            dir=target_dir,
            prefix=".sonnen_dl_",
            suffix=".tmp",
            delete=False,
        ) as tmp_file:
            tmp_path = tmp_file.name
            tmp_file.write(encoded)
            tmp_file.flush()
            os.fsync(tmp_file.fileno())
        os.replace(tmp_path, target_path)
        tmp_path = None
        return len(encoded)
    finally:
        if tmp_path and os.path.exists(tmp_path):
            try:
                os.unlink(tmp_path)
            except OSError:
                pass


def _extract_auth_code(location: str, redirect_uri: str) -> Optional[str]:
    """Return OAuth authorization code if redirect location targets redirect_uri."""
    parsed_loc = urlparse(location)
    parsed_red = urlparse(redirect_uri)
    if parsed_loc.scheme != parsed_red.scheme or parsed_loc.netloc != parsed_red.netloc:
        return None
    if parsed_loc.path.rstrip("/") != parsed_red.path.rstrip("/"):
        return None
    code_values = parse_qs(parsed_loc.query).get("code")
    return code_values[0] if code_values else None


class SonnenCloudClient:
    """HTTP client for authenticating with SonnenID and downloading hourly statistics CSV."""

    def __init__(
        self,
        config: SonnenCloudConfig,
        session: Optional[requests.Session] = None,
        sleep_fn: Callable[[float], None] = time.sleep,
    ) -> None:
        if not config.email or not config.password:
            raise ValueError("Sonnen Cloud email and password are required.")
        self.config = config
        self.session = session or requests.Session()
        self.sleep_fn = sleep_fn
        self._access_token: Optional[str] = None
        self._site_id: Optional[str] = config.site_id

    @property
    def _account_base(self) -> str:
        return self.config.account_base_url.rstrip("/")

    @property
    def _api_base(self) -> str:
        return self.config.api_base_url.rstrip("/")

    def _api_headers(self) -> Dict[str, str]:
        if not self._access_token:
            raise SonnenAuthError("Not authenticated with Sonnen Cloud.")
        return {
            "Authorization": f"Bearer {self._access_token}",
            "Accept": "application/json,application/vnd.api+json",
            "Origin": "https://my.sonnen.de",
        }

    def _request_with_retry(self, method: str, url: str, **kwargs) -> requests.Response:
        """Execute an HTTP request with exponential backoff on transient failures."""
        kwargs.setdefault("timeout", self.config.timeout_seconds)
        attempts = max(1, self.config.max_retries)
        for attempt in range(1, attempts + 1):
            try:
                response = self.session.request(method, url, **kwargs)
            except requests.RequestException as exc:
                if attempt >= attempts:
                    raise SonnenCloudError(f"Request failed after {attempts} attempts: {method} {url}") from exc
                delay = self.config.backoff_base_seconds * (2 ** (attempt - 1))
                logger.warning("Transient network error on %s %s (attempt %d/%d); retrying in %.1fs",
                               method, url, attempt, attempts, delay)
                self.sleep_fn(delay)
                continue

            if response.status_code in RETRYABLE_STATUS_CODES and attempt < attempts:
                delay = self.config.backoff_base_seconds * (2 ** (attempt - 1))
                logger.warning("HTTP %d from %s (attempt %d/%d); retrying in %.1fs",
                               response.status_code, url, attempt, attempts, delay)
                self.sleep_fn(delay)
                continue

            return response

        raise SonnenCloudError(f"Request exhausted retries: {method} {url}")

    def _submit_sign_in_for_code(self, sign_in_url: str, authenticity_token: str) -> str:
        """POST credentials to Rails sign-in form and follow redirects until OAuth code appears."""
        form_data = {
            "authenticity_token": authenticity_token,
            "user[email]": self.config.email,
            "user[password]": self.config.password,
            "user[remember_me]": "0",
            "commit": "Log in",
        }
        response = self._request_with_retry(
            "POST",
            sign_in_url,
            data=form_data,
            allow_redirects=False,
        )

        current_url = sign_in_url
        for _ in range(MAX_LOGIN_REDIRECTS):
            if response.status_code not in (301, 302, 303, 307, 308):
                break
            location = response.headers.get("Location", "")
            if not location:
                break
            next_url = urljoin(current_url, location)
            code = _extract_auth_code(next_url, self.config.redirect_uri)
            if code:
                return code
            current_url = next_url
            response = self._request_with_retry("GET", next_url, allow_redirects=False)

        raise SonnenAuthError(
            f"SonnenID sign-in failed (HTTP {response.status_code}); check email/password or account prompts."
        )

    def _exchange_code_for_token(self, code: str, code_verifier: str) -> str:
        """Exchange OAuth authorization code and PKCE verifier for a Bearer access token."""
        token_url = f"{self._account_base}/oauth/token"
        payload = {
            "grant_type": "authorization_code",
            "code": code,
            "client_id": self.config.client_id,
            "redirect_uri": self.config.redirect_uri,
            "code_verifier": code_verifier,
        }
        response = self._request_with_retry("POST", token_url, data=payload)
        if response.status_code != 200:
            raise SonnenAuthError(f"OAuth token exchange failed with HTTP {response.status_code}.")
        try:
            body = response.json()
        except ValueError as exc:
            raise SonnenAuthError("OAuth token endpoint returned non-JSON response.") from exc
        access_token = body.get("access_token")
        if not access_token:
            raise SonnenAuthError("OAuth token response missing access_token.")
        return str(access_token)

    def authenticate(self) -> str:
        """Run full OAuth 2.0 Authorization Code + PKCE sign-in and cache Bearer token."""
        verifier, challenge = generate_pkce_pair()
        nonce = secrets.token_urlsafe(12)
        authorize_url = f"{self._account_base}/oauth/authorize"
        params = {
            "client_id": self.config.client_id,
            "response_type": "code",
            "redirect_uri": self.config.redirect_uri,
            "code_challenge": challenge,
            "nonce": nonce,
            "code_challenge_method": "S256",
            "locale": "en",
        }
        logger.info("Starting SonnenID OAuth PKCE authorization flow...")
        auth_page = self._request_with_retry("GET", authorize_url, params=params, allow_redirects=True)
        if auth_page.status_code != 200:
            raise SonnenAuthError(f"Authorization page returned HTTP {auth_page.status_code}.")

        authenticity_token = extract_authenticity_token(auth_page.text)
        sign_in_url = auth_page.url or f"{self._account_base}/users/sign_in"
        code = self._submit_sign_in_for_code(sign_in_url, authenticity_token)
        self._access_token = self._exchange_code_for_token(code, verifier)
        logger.info("Successfully authenticated with SonnenID.")
        return self._access_token

    def resolve_site_id(self) -> str:
        """Return configured site ID or discover the account's first site via JSON:API."""
        if self._site_id:
            return self._site_id
        if not self._access_token:
            self.authenticate()

        me_resp = self._request_with_retry("GET", f"{self._api_base}/v1/users/me", headers=self._api_headers())
        if me_resp.status_code in (401, 403):
            raise SonnenAuthError(f"Unauthorized calling /v1/users/me (HTTP {me_resp.status_code}).")
        if me_resp.status_code != 200:
            raise SonnenCloudError(f"Failed to fetch user profile (HTTP {me_resp.status_code}).")
        user_id = (me_resp.json().get("data") or {}).get("id")
        if not user_id:
            raise SonnenCloudError("User profile response missing data.id.")

        sites_resp = self._request_with_retry(
            "GET",
            f"{self._api_base}/v1/users/{user_id}/sites",
            params={"include": "battery_systems", "page[limit]": 10, "page[number]": 1},
            headers=self._api_headers(),
        )
        if sites_resp.status_code in (401, 403):
            raise SonnenAuthError(f"Unauthorized fetching user sites (HTTP {sites_resp.status_code}).")
        if sites_resp.status_code != 200:
            raise SonnenCloudError(f"Failed to fetch user sites (HTTP {sites_resp.status_code}).")

        sites = sites_resp.json().get("data") or []
        if not sites or not sites[0].get("id"):
            raise SonnenCloudError("No Sonnen sites found on account.")
        self._site_id = str(sites[0]["id"])
        logger.info("Resolved Sonnen site ID successfully.")
        return self._site_id

    def fetch_hourly_csv_text(
        self,
        start_at: datetime,
        end_at: datetime,
        site_id: Optional[str] = None,
    ) -> Tuple[str, str]:
        """Fetch raw hourly statistics CSV text and return `(csv_text, resolved_site_id)`."""
        if not self._access_token:
            self.authenticate()
        resolved_site = site_id or self.resolve_site_id()
        start_str = format_utc_millis(start_at)
        end_str = format_utc_millis(end_at)
        params = {
            "filter[start_at]": start_str,
            "filter[end_at]": end_str,
            "filter[resolution]": "1-hour",
            "filter[fields]": ",".join(DEFAULT_EXPORT_FIELDS),
        }
        url = f"{self._api_base}/v2/sites/{resolved_site}/statistics.csv"
        logger.info("Fetching hourly Sonnen CSV from %s to %s...", start_str, end_str)
        response = self._request_with_retry("GET", url, params=params, headers=self._api_headers())
        if response.status_code in (401, 403):
            raise SonnenAuthError(f"Unauthorized downloading statistics CSV (HTTP {response.status_code}).")
        if response.status_code != 200:
            raise SonnenCloudError(f"Statistics CSV download failed (HTTP {response.status_code}).")
        return response.text, resolved_site

    def download_hourly_csv(
        self,
        output_dir: str,
        run_date: Optional[date] = None,
        days: int = 30,
        start_at: Optional[datetime] = None,
        end_at: Optional[datetime] = None,
    ) -> DownloadResult:
        """Download, validate, and atomically save `sonnen_energy_data_YYYY-MM-DD.csv`."""
        tz = get_local_timezone(self.config.timezone_name)
        effective_run_date = run_date or datetime.now(tz).date()
        if start_at is None or end_at is None:
            computed_start, computed_end = compute_export_window(
                reference_date=effective_run_date,
                days=days,
                timezone_name=self.config.timezone_name,
            )
            start_at = start_at or computed_start
            end_at = end_at or computed_end

        if start_at >= end_at:
            raise ValueError("start_at must be earlier than end_at.")

        filename = f"sonnen_energy_data_{effective_run_date.isoformat()}.csv"
        target_path = os.path.join(output_dir, filename)
        csv_text, resolved_site = self.fetch_hourly_csv_text(start_at=start_at, end_at=end_at)
        try:
            row_count, first_ts, last_ts = validate_sonnen_hourly_csv(csv_text)
        except SonnenValidationError as exc:
            failed_path = f"{target_path}.failed"
            _write_file_atomically(failed_path, csv_text)
            logger.warning("Saved invalid Sonnen CSV response for troubleshooting to %s", failed_path)
            raise SonnenValidationError(f"{exc} (raw response saved to {failed_path})") from exc

        bytes_written = _write_file_atomically(target_path, csv_text)
        failed_path = f"{target_path}.failed"
        if os.path.exists(failed_path):
            try:
                os.unlink(failed_path)
            except OSError:
                pass
        logger.info(
            "Saved %d hourly rows (%s to %s) to %s (%d bytes).",
            row_count,
            first_ts,
            last_ts,
            target_path,
            bytes_written,
        )
        return DownloadResult(
            output_path=target_path,
            site_id=resolved_site,
            start_at=format_utc_millis(start_at),
            end_at=format_utc_millis(end_at),
            row_count=row_count,
            first_timestamp=first_ts,
            last_timestamp=last_ts,
            bytes_written=bytes_written,
        )
