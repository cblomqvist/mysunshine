"""Offline unit tests for Sonnen Cloud OAuth2 PKCE client and fetch_sonnen_data CLI."""

from datetime import date, datetime, timezone
import os
from urllib.parse import parse_qs, urlparse

import pytest
import requests

import fetch_sonnen_data
from src.sonnen_cloud import (
    DEFAULT_ACCOUNT_BASE_URL,
    DEFAULT_API_BASE_URL,
    DEFAULT_OAUTH_CLIENT_ID,
    SonnenAuthError,
    SonnenCloudClient,
    SonnenCloudConfig,
    SonnenValidationError,
    compute_export_window,
    extract_authenticity_token,
    format_utc_millis,
    generate_pkce_pair,
    validate_sonnen_hourly_csv,
)

SAMPLE_LOGIN_HTML = """
<!DOCTYPE html>
<html>
  <head><meta name="csrf-token" content="meta-csrf-fallback" /></head>
  <body>
    <form action="/users/sign_in" method="post">
      <input type="hidden" name="authenticity_token" value="form-csrf-123" />
      <input type="email" name="user[email]" />
      <input type="password" name="user[password]" />
    </form>
  </body>
</html>
"""

VALID_CSV = "\n".join(
    [
        (
            "timestamp,measurements_count,produced_energy,consumed_energy,"
            "battery_charged_energy,battery_discharged_energy,grid_feedin_energy,grid_purchase_energy"
        ),
        "2026-12-01T00:00:00+01:00,60,0,410,0,0,0,410",
        "2026-12-01T01:00:00+01:00,60,5,390,100,0,0,485",
    ]
) + "\n"

VALID_V2_CSV = "\n".join(
    [
        (
            "timestamp,produced_energy,consumed_energy,"
            "battery_charged_energy,battery_discharged_energy,grid_feedin_energy,grid_purchase_energy"
        ),
        "2026-12-02T00:00:00+01:00,0,469,0,0,0,467",
        "2026-12-02T01:00:00+01:00,0,437,0,0,0,437",
    ]
) + "\n"


class FakeResponse:
    """Minimal requests.Response stand-in for offline mocked flows."""

    def __init__(self, status_code=200, text="", json_data=None, headers=None, url=""):
        self.status_code = status_code
        self.text = text
        self._json_data = json_data
        self.headers = headers or {}
        self.url = url

    def json(self):
        if self._json_data is None:
            raise ValueError("No JSON payload")
        return self._json_data


class FakeSession:
    """Deterministic fake session verifying the exact Sonnen Cloud HTTP sequence."""

    def __init__(self, responder):
        self.responder = responder
        self.calls = []

    def request(self, method, url, **kwargs):
        self.calls.append((method, url, kwargs))
        return self.responder(method, url, kwargs)


def _make_config(site_id=None, max_retries=3):
    return SonnenCloudConfig(
        email="user@example.invalid",
        password="not-a-real-password",
        site_id=site_id,
        max_retries=max_retries,
        backoff_base_seconds=0.01,
    )


def _happy_responder(csv_text=VALID_CSV, user_id="user-uuid-1", site_id="site-uuid-1"):
    def _respond(method, url, kwargs):
        if method == "GET" and url == f"{DEFAULT_ACCOUNT_BASE_URL}/oauth/authorize":
            params = kwargs["params"]
            assert params["client_id"] == DEFAULT_OAUTH_CLIENT_ID
            assert params["code_challenge_method"] == "S256"
            assert params["response_type"] == "code"
            return FakeResponse(200, text=SAMPLE_LOGIN_HTML, url=f"{DEFAULT_ACCOUNT_BASE_URL}/users/sign_in")
        if method == "POST" and url == f"{DEFAULT_ACCOUNT_BASE_URL}/users/sign_in":
            assert kwargs["data"]["authenticity_token"] == "form-csrf-123"
            assert kwargs["data"]["user[email]"] == "user@example.invalid"
            assert kwargs["data"]["user[remember_me]"] == "0"
            return FakeResponse(
                302,
                headers={"Location": "https://my.sonnen.de/?code=mock-auth-code"},
                url=url,
            )
        if method == "POST" and url == f"{DEFAULT_ACCOUNT_BASE_URL}/oauth/token":
            assert kwargs["data"]["grant_type"] == "authorization_code"
            assert kwargs["data"]["code"] == "mock-auth-code"
            assert kwargs["data"]["client_id"] == DEFAULT_OAUTH_CLIENT_ID
            assert kwargs["data"]["code_verifier"]
            return FakeResponse(200, json_data={"access_token": "mock-bearer-token", "token_type": "Bearer"})
        if method == "GET" and url == f"{DEFAULT_API_BASE_URL}/v1/users/me":
            assert kwargs["headers"]["Authorization"] == "Bearer mock-bearer-token"
            return FakeResponse(200, json_data={"data": {"id": user_id, "type": "users"}})
        if method == "GET" and url == f"{DEFAULT_API_BASE_URL}/v1/users/{user_id}/sites":
            assert kwargs["params"]["include"] == "battery_systems"
            return FakeResponse(200, json_data={"data": [{"id": site_id, "type": "sites"}]})
        if method == "GET" and url == f"{DEFAULT_API_BASE_URL}/v2/sites/{site_id}/statistics.csv":
            assert kwargs["headers"]["Authorization"] == "Bearer mock-bearer-token"
            assert kwargs["params"]["filter[resolution]"] == "1-hour"
            assert "produced_energy" in kwargs["params"]["filter[fields]"]
            return FakeResponse(200, text=csv_text)
        raise AssertionError(f"Unexpected HTTP call: {method} {url}")

    return _respond


def test_pkce_pair_s256():
    verifier, challenge = generate_pkce_pair()
    assert len(verifier) >= 43
    assert "=" not in challenge
    assert verifier != challenge


def test_extract_authenticity_token_form_meta_and_missing():
    assert extract_authenticity_token(SAMPLE_LOGIN_HTML) == "form-csrf-123"
    meta_only = '<html><head><meta name="csrf-token" content="meta-only-456" /></head></html>'
    assert extract_authenticity_token(meta_only) == "meta-only-456"
    with pytest.raises(SonnenAuthError):
        extract_authenticity_token("<html><body>No token here</body></html>")


def test_compute_export_window_cet_and_cest():
    start_cet, end_cet = compute_export_window(reference_date=date(2027, 1, 1), days=30)
    assert format_utc_millis(start_cet) == "2026-12-01T23:00:00.000Z"
    assert format_utc_millis(end_cet) == "2026-12-31T23:00:00.000Z"

    start_cest, end_cest = compute_export_window(reference_date=date(2026, 7, 15), days=30)
    assert format_utc_millis(start_cest) == "2026-06-14T22:00:00.000Z"
    assert format_utc_millis(end_cest) == "2026-07-14T22:00:00.000Z"


def test_validate_sonnen_hourly_csv_valid_and_invalid():
    count, first_ts, last_ts = validate_sonnen_hourly_csv("\ufeff" + VALID_CSV)
    assert count == 2
    assert first_ts == "2026-12-01T00:00:00+01:00"
    assert last_ts == "2026-12-01T01:00:00+01:00"

    v2_count, v2_first, v2_last = validate_sonnen_hourly_csv(VALID_V2_CSV)
    assert v2_count == 2
    assert v2_first == "2026-12-02T00:00:00+01:00"
    assert v2_last == "2026-12-02T01:00:00+01:00"

    with pytest.raises(SonnenValidationError):
        validate_sonnen_hourly_csv("")
    with pytest.raises(SonnenValidationError):
        validate_sonnen_hourly_csv("timestamp,measurements_count\n2026-12-01T00:00:00+01:00,60\n")
    with pytest.raises(SonnenValidationError):
        header_only = VALID_CSV.splitlines()[0] + "\n"
        validate_sonnen_hourly_csv(header_only)
    with pytest.raises(SonnenValidationError):
        validate_sonnen_hourly_csv(VALID_CSV.replace("2026-12-01T00:00:00+01:00", "not-a-timestamp"))
    with pytest.raises(SonnenValidationError):
        validate_sonnen_hourly_csv(VALID_CSV.replace(",60,0,410,", ",-1,0,410,"))
    with pytest.raises(SonnenValidationError):
        validate_sonnen_hourly_csv(VALID_CSV.replace(",410,0,0,0,410", ",nan,0,0,0,410"))


def test_full_download_flow_and_atomic_same_day_overwrite(tmp_path):
    session = FakeSession(_happy_responder())
    client = SonnenCloudClient(_make_config(), session=session, sleep_fn=lambda _: None)

    result = client.download_hourly_csv(output_dir=str(tmp_path), run_date=date(2027, 1, 1))
    assert os.path.basename(result.output_path) == "sonnen_energy_data_2027-01-01.csv"
    assert result.site_id == "site-uuid-1"
    assert result.row_count == 2
    assert result.start_at == "2026-12-01T23:00:00.000Z"
    assert result.end_at == "2026-12-31T23:00:00.000Z"
    assert open(result.output_path, "r", encoding="utf-8").read() == VALID_CSV

    # Same-day re-run atomically overwrites target with fresh data
    updated_csv = VALID_CSV + "2026-12-01T02:00:00+01:00,60,0,350,0,0,0,350\n"
    session2 = FakeSession(_happy_responder(csv_text=updated_csv))
    client2 = SonnenCloudClient(_make_config(), session=session2, sleep_fn=lambda _: None)
    result2 = client2.download_hourly_csv(output_dir=str(tmp_path), run_date=date(2027, 1, 1))
    assert result2.row_count == 3
    assert open(result2.output_path, "r", encoding="utf-8").read() == updated_csv
    assert os.listdir(tmp_path) == ["sonnen_energy_data_2027-01-01.csv"]


def test_explicit_site_id_skips_discovery_calls(tmp_path):
    def _respond(method, url, kwargs):
        assert "/v1/users/" not in url
        return _happy_responder(site_id="explicit-site")(method, url, kwargs)

    session = FakeSession(_respond)
    client = SonnenCloudClient(_make_config(site_id="explicit-site"), session=session, sleep_fn=lambda _: None)
    result = client.download_hourly_csv(output_dir=str(tmp_path), run_date=date(2027, 1, 1))
    assert result.site_id == "explicit-site"


def test_auth_failure_raises_and_preserves_existing_file(tmp_path):
    existing = tmp_path / "sonnen_energy_data_2027-01-01.csv"
    existing.write_text("KEEP_EXISTING", encoding="utf-8")

    def _bad_login(method, url, kwargs):
        if method == "GET":
            return FakeResponse(200, text=SAMPLE_LOGIN_HTML, url=f"{DEFAULT_ACCOUNT_BASE_URL}/users/sign_in")
        return FakeResponse(200, text=SAMPLE_LOGIN_HTML, url=f"{DEFAULT_ACCOUNT_BASE_URL}/users/sign_in")

    client = SonnenCloudClient(_make_config(), session=FakeSession(_bad_login), sleep_fn=lambda _: None)
    with pytest.raises(SonnenAuthError):
        client.download_hourly_csv(output_dir=str(tmp_path), run_date=date(2027, 1, 1))
    assert existing.read_text(encoding="utf-8") == "KEEP_EXISTING"


def test_transient_503_and_network_error_retry_succeeds(tmp_path):
    attempts = {"csv": 0}
    sleeps = []

    def _flaky(method, url, kwargs):
        if url.endswith("/statistics.csv"):
            attempts["csv"] += 1
            if attempts["csv"] == 1:
                raise requests.ConnectionError("temporary drop")
            if attempts["csv"] == 2:
                return FakeResponse(503, text="Service Unavailable")
        return _happy_responder()(method, url, kwargs)

    client = SonnenCloudClient(
        _make_config(max_retries=3),
        session=FakeSession(_flaky),
        sleep_fn=sleeps.append,
    )
    result = client.download_hourly_csv(output_dir=str(tmp_path), run_date=date(2027, 1, 1))
    assert result.row_count == 2
    assert attempts["csv"] == 3
    assert sleeps == [0.01, 0.02]


def test_validation_failure_preserves_existing_file_and_cleans_temp(tmp_path):
    from src.financial_engine.multi_res import SonnenHourlyIngestor

    existing = tmp_path / "sonnen_energy_data_2027-01-01.csv"
    existing.write_text("KEEP_EXISTING", encoding="utf-8")

    session = FakeSession(_happy_responder(csv_text="bad,csv\n1,2\n"))
    client = SonnenCloudClient(_make_config(), session=session, sleep_fn=lambda _: None)
    with pytest.raises(SonnenValidationError) as exc_info:
        client.download_hourly_csv(output_dir=str(tmp_path), run_date=date(2027, 1, 1))

    msg = str(exc_info.value)
    assert "found headers:" in msg
    assert ".failed" in msg
    assert existing.read_text(encoding="utf-8") == "KEEP_EXISTING"

    failed_file = tmp_path / "sonnen_energy_data_2027-01-01.csv.failed"
    assert failed_file.exists()
    assert failed_file.read_text(encoding="utf-8") == "bad,csv\n1,2\n"
    assert sorted(os.listdir(tmp_path)) == [
        "sonnen_energy_data_2027-01-01.csv",
        "sonnen_energy_data_2027-01-01.csv.failed",
    ]
    assert SonnenHourlyIngestor.find_hourly_files(str(tmp_path)) == [str(existing)]

    # Subsequent successful download removes the stale .failed file
    ok_session = FakeSession(_happy_responder(csv_text=VALID_V2_CSV))
    ok_client = SonnenCloudClient(_make_config(), session=ok_session, sleep_fn=lambda _: None)
    result = ok_client.download_hourly_csv(output_dir=str(tmp_path), run_date=date(2027, 1, 1))
    assert result.row_count == 2
    assert not failed_file.exists()
    assert os.listdir(tmp_path) == ["sonnen_energy_data_2027-01-01.csv"]


def test_cli_exit_codes_and_output_dir_precedence(tmp_path, monkeypatch):
    monkeypatch.delenv("SONNEN_CLOUD_EMAIL", raising=False)
    monkeypatch.delenv("SONNEN_CLOUD_PASSWORD", raising=False)
    monkeypatch.delenv("SONNEN_OUTPUT_DIR", raising=False)
    monkeypatch.setattr(fetch_sonnen_data, "_load_env", lambda _path: None)

    assert fetch_sonnen_data.main(["--output-dir", str(tmp_path)]) == fetch_sonnen_data.EXIT_CONFIG

    env_dir = tmp_path / "from_env"
    cli_dir = tmp_path / "from_cli"
    monkeypatch.setenv("SONNEN_CLOUD_EMAIL", "user@example.invalid")
    monkeypatch.setenv("SONNEN_CLOUD_PASSWORD", "pw")
    monkeypatch.setenv("SONNEN_OUTPUT_DIR", str(env_dir))

    def _fake_download_ok(self, output_dir, run_date=None, days=30, start_at=None, end_at=None):
        os.makedirs(output_dir, exist_ok=True)
        out = os.path.join(output_dir, f"sonnen_energy_data_{run_date.isoformat()}.csv")
        open(out, "w", encoding="utf-8").write(VALID_CSV)
        return type(
            "Res",
            (),
            {
                "output_path": out,
                "row_count": 2,
                "first_timestamp": "2026-12-01T00:00:00+01:00",
                "last_timestamp": "2026-12-01T01:00:00+01:00",
            },
        )()

    monkeypatch.setattr(SonnenCloudClient, "download_hourly_csv", _fake_download_ok)
    assert fetch_sonnen_data.main(["--run-date", "2027-01-01"]) == fetch_sonnen_data.EXIT_OK
    assert (env_dir / "sonnen_energy_data_2027-01-01.csv").exists()

    assert fetch_sonnen_data.main(["-o", str(cli_dir), "--run-date", "2027-01-01"]) == fetch_sonnen_data.EXIT_OK
    assert (cli_dir / "sonnen_energy_data_2027-01-01.csv").exists()

    def _raise_auth(self, **kwargs):
        raise SonnenAuthError("bad creds")

    monkeypatch.setattr(SonnenCloudClient, "download_hourly_csv", _raise_auth)
    assert fetch_sonnen_data.main(["-o", str(cli_dir)]) == fetch_sonnen_data.EXIT_AUTH

    def _raise_val(self, **kwargs):
        raise SonnenValidationError("bad csv")

    monkeypatch.setattr(SonnenCloudClient, "download_hourly_csv", _raise_val)
    assert fetch_sonnen_data.main(["-o", str(cli_dir)]) == fetch_sonnen_data.EXIT_VALIDATION


def test_redirect_query_extraction_handles_relative_and_multi_hop():
    seen = []

    def _multi_hop(method, url, kwargs):
        seen.append((method, url))
        if method == "GET" and url.endswith("/oauth/authorize"):
            return FakeResponse(200, text=SAMPLE_LOGIN_HTML, url=f"{DEFAULT_ACCOUNT_BASE_URL}/users/sign_in")
        if method == "POST" and url.endswith("/users/sign_in"):
            return FakeResponse(302, headers={"Location": "/oauth/authorize?resume=1"}, url=url)
        if method == "GET" and url.endswith("/oauth/authorize?resume=1"):
            return FakeResponse(302, headers={"Location": "https://my.sonnen.de/?code=hop-code"}, url=url)
        if method == "POST" and url.endswith("/oauth/token"):
            assert kwargs["data"]["code"] == "hop-code"
            return FakeResponse(200, json_data={"access_token": "tok"})
        raise AssertionError(f"Unexpected call: {method} {url}")

    client = SonnenCloudClient(_make_config(site_id="s1"), session=FakeSession(_multi_hop), sleep_fn=lambda _: None)
    assert client.authenticate() == "tok"
    assert ("GET", f"{DEFAULT_ACCOUNT_BASE_URL}/oauth/authorize?resume=1") in seen
    assert urlparse("https://my.sonnen.de/?code=hop-code").netloc == "my.sonnen.de"
    assert parse_qs("code=hop-code")["code"] == ["hop-code"]


def test_explicit_start_end_bounds_passed_to_api(tmp_path):
    captured = {}

    def _capture(method, url, kwargs):
        if url.endswith("/statistics.csv"):
            captured.update(kwargs["params"])
        return _happy_responder()(method, url, kwargs)

    client = SonnenCloudClient(_make_config(), session=FakeSession(_capture), sleep_fn=lambda _: None)
    start = datetime(2026, 12, 1, 23, 0, tzinfo=timezone.utc)
    end = datetime(2026, 12, 31, 23, 0, tzinfo=timezone.utc)
    client.download_hourly_csv(output_dir=str(tmp_path), run_date=date(2027, 1, 1), start_at=start, end_at=end)
    assert captured["filter[start_at]"] == "2026-12-01T23:00:00.000Z"
    assert captured["filter[end_at]"] == "2026-12-31T23:00:00.000Z"
