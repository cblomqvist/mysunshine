#!/usr/bin/env python3
"""Standalone CLI to download rolling high-resolution hourly energy CSVs from Sonnen Cloud."""

import argparse
import logging
import os
import sys
from datetime import date, datetime, timezone
from typing import Optional, Sequence

from dotenv import load_dotenv

from src.sonnen_cloud import (
    SonnenAuthError,
    SonnenCloudClient,
    SonnenCloudConfig,
    SonnenCloudError,
    SonnenValidationError,
    get_local_timezone,
)

EXIT_OK = 0
EXIT_ERROR = 1
EXIT_CONFIG = 2
EXIT_AUTH = 3
EXIT_VALIDATION = 4


def _parse_iso_date(value: str) -> date:
    """Parse YYYY-MM-DD into a date object."""
    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"Invalid date '{value}'; expected YYYY-MM-DD.") from exc


def _parse_bound_datetime(value: str, timezone_name: str) -> datetime:
    """Parse YYYY-MM-DD (local midnight) or ISO-8601 datetime into an aware UTC datetime."""
    tz = get_local_timezone(timezone_name)
    if len(value) == 10:
        d = date.fromisoformat(value)
        return datetime(d.year, d.month, d.day, 0, 0, 0, tzinfo=tz).astimezone(timezone.utc)
    dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=tz)
    return dt.astimezone(timezone.utc)


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Download rolling 30-day high-resolution hourly CSV energy data from Sonnen Cloud."
    )
    parser.add_argument(
        "--env-file",
        default=None,
        help="Optional path to .env file (default: load repository .env if present).",
    )
    parser.add_argument(
        "-o",
        "--output-dir",
        default=None,
        help="Target directory for CSV output (default: SONNEN_OUTPUT_DIR or data/sonnen/hourly).",
    )
    parser.add_argument(
        "--days",
        type=int,
        default=30,
        help="Number of rolling days to download when --start/--end are omitted (default: 30).",
    )
    parser.add_argument(
        "--start",
        default=None,
        help="Optional explicit start bound (YYYY-MM-DD or ISO-8601).",
    )
    parser.add_argument(
        "--end",
        default=None,
        help="Optional explicit end bound (YYYY-MM-DD or ISO-8601).",
    )
    parser.add_argument(
        "--run-date",
        type=_parse_iso_date,
        default=None,
        help="Override ISO date used in output filename sonnen_energy_data_YYYY-MM-DD.csv.",
    )
    parser.add_argument("--email", default=None, help="Override SONNEN_CLOUD_EMAIL.")
    parser.add_argument("--password", default=None, help="Override SONNEN_CLOUD_PASSWORD.")
    parser.add_argument("--site-id", default=None, help="Override SONNEN_SITE_ID.")
    parser.add_argument(
        "--timeout",
        type=float,
        default=30.0,
        help="HTTP timeout per request in seconds (default: 30.0).",
    )
    parser.add_argument(
        "--retries",
        type=int,
        default=3,
        help="Max attempts for transient network/5xx errors (default: 3).",
    )
    parser.add_argument(
        "-v",
        "--verbose",
        action="store_true",
        help="Enable debug logging (secrets are never logged).",
    )
    return parser


def _resolve_output_dir(cli_output_dir: Optional[str]) -> str:
    repo_root = os.path.dirname(os.path.abspath(__file__))
    default_dir = os.path.join(repo_root, "data", "sonnen", "hourly")
    return cli_output_dir or os.getenv("SONNEN_OUTPUT_DIR") or default_dir


def _load_env(env_file: Optional[str]) -> None:
    if env_file:
        if not os.path.exists(env_file):
            raise FileNotFoundError(f"Env file not found: {env_file}")
        load_dotenv(dotenv_path=env_file, override=False)
    else:
        repo_env = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env")
        load_dotenv(dotenv_path=repo_env if os.path.exists(repo_env) else None, override=False)


def _execute_download(
    client: SonnenCloudClient,
    output_dir: str,
    args: argparse.Namespace,
    start_dt: Optional[datetime],
    end_dt: Optional[datetime],
) -> int:
    """Run download and translate errors into stable CLI exit codes."""
    try:
        result = client.download_hourly_csv(
            output_dir=output_dir,
            run_date=args.run_date,
            days=args.days,
            start_at=start_dt,
            end_at=end_dt,
        )
    except ValueError as exc:
        logging.error("Configuration error: %s", exc)
        return EXIT_CONFIG
    except SonnenAuthError as exc:
        logging.error("Authentication failed: %s", exc)
        return EXIT_AUTH
    except SonnenValidationError as exc:
        logging.error("CSV validation failed: %s", exc)
        return EXIT_VALIDATION
    except SonnenCloudError as exc:
        logging.error("Sonnen Cloud download failed: %s", exc)
        return EXIT_ERROR
    except Exception as exc:  # pragma: no cover - defensive CLI guard
        logging.error("Unexpected error: %s", exc)
        return EXIT_ERROR

    logging.info(
        "Done: %s (%d rows, %s -> %s)",
        result.output_path,
        result.row_count,
        result.first_timestamp,
        result.last_timestamp,
    )
    return EXIT_OK


def main(argv: Optional[Sequence[str]] = None) -> int:
    """CLI entrypoint returning explicit non-zero exit codes on failure."""
    args = _build_parser().parse_args(argv)
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )

    try:
        _load_env(args.env_file)
    except FileNotFoundError as exc:
        logging.error("%s", exc)
        return EXIT_CONFIG

    email = args.email or os.getenv("SONNEN_CLOUD_EMAIL", "")
    password = args.password or os.getenv("SONNEN_CLOUD_PASSWORD", "")
    if not email or not password:
        logging.error("Missing Sonnen Cloud credentials. Set SONNEN_CLOUD_EMAIL and SONNEN_CLOUD_PASSWORD.")
        return EXIT_CONFIG

    try:
        start_dt = _parse_bound_datetime(args.start, "Europe/Stockholm") if args.start else None
        end_dt = _parse_bound_datetime(args.end, "Europe/Stockholm") if args.end else None
    except ValueError as exc:
        logging.error("Invalid --start/--end value: %s", exc)
        return EXIT_CONFIG

    config = SonnenCloudConfig(
        email=email,
        password=password,
        site_id=args.site_id or os.getenv("SONNEN_SITE_ID") or None,
        timeout_seconds=args.timeout,
        max_retries=args.retries,
    )
    return _execute_download(
        client=SonnenCloudClient(config=config),
        output_dir=_resolve_output_dir(args.output_dir),
        args=args,
        start_dt=start_dt,
        end_dt=end_dt,
    )


if __name__ == "__main__":
    sys.exit(main())
