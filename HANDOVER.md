# MySunshine Project Handover & Session State

> **Protocol**: This document serves as the single source of truth for cross-session continuity.
> 1. **Session Start**: When starting a fresh chat session or resuming after context compaction/restart, review this file and [prd.md](file:///c:/Users/chris/.gemini/antigravity-ide/scratch/mysunshine/prd.md) first.
> 2. **Session / Step Close**: At the conclusion of every step or milestone:
>    * Update `HANDOVER.md` with completed work, key findings, and updated metrics.
>    * **Always include a copy-pasteable prompt for the next step/phase** in `HANDOVER.md`.
>    * **Always suggest a ready-to-use Git commit message in your chat response** when finishing a step or milestone.
>    * **Whenever a Pull Request (PR) is suitable** (e.g., upon completing a milestone or feature branch), suggest opening a PR and generate a ready-to-use **PR title and description** in your chat response.

---

## 1. Current Status & Active Milestone

* **Active Phase**: **Sonnen Cloud High-Res Data Retrieval — Live-Verified & Full-Year 2026 (`365` Days) Ingested** (`feature/sonnen-data-retrieval`)
* **Current Branch**: `feature/sonnen-data-retrieval` (rebased onto `main` @ `a45dba1`, Part 1 at `6a68bad`)
* **Pre-Push Validation State**: **100% Green** (`77 passed, 1 hardware test skipped` across `78 collected tests`, 0 critical flake8 errors, 20 pre-existing advisory warnings).

---

## 2. Completed Work Summary (Sonnen Cloud Design, GUI Overhaul, Dec 30 Data Update & Milestones 5.5–7)

### A. Sonnen Cloud High-Res Data Retrieval & `data/` Reorganization (`feature/sonnen-data-retrieval` — Live-Verified Jan 1, 2027)
1. **Locked Design Decisions**:
   * **Data Source & Scope**: Sonnen Cloud API (`my.sonnen.de` backend, matching the web portal and mobile app); **hourly hi-res export only** (rolling ~30-day window); **download-only** (no auto git commit/push, no spot-price fetch, no dashboard re-bake).
   * **Transport & Auth**: Pure Python HTTP via `requests` (zero browser/Playwright overhead). Single Sonnen system; email + password (no 2FA) configured via `.env` / env vars (`SONNEN_CLOUD_EMAIL`, `SONNEN_CLOUD_PASSWORD`, optional `SONNEN_SITE_ID`, plus optional `--env-file` / CLI overrides).
   * **CLI Packaging & Storage**: Standalone Python CLI (`fetch_sonnen_data.py` + `src/sonnen_cloud/`) matching `fetch_prices.py`, for user-managed scheduling on an always-on home server/NAS/Raspberry Pi/Docker host. Saves periodic overlapping snapshots named `sonnen_energy_data_YYYY-MM-DD.csv` (using the **download/run date**) to `data/sonnen/hourly/` by default (configurable via `--output-dir` / `-o` or `SONNEN_OUTPUT_DIR`).
   * **Validation, Reliability & Observability (v1)**: Download to temp file → verify all 7 core Sonnen CSV headers (`timestamp`, `produced_energy`, `consumed_energy`, `battery_charged_energy`, `battery_discharged_energy`, `grid_feedin_energy`, `grid_purchase_energy`; `measurements_count` optional, defaulting to `60` in `SonnenHourlyIngestor`) + non-empty parseable hourly rows → retry with backoff on transient network/5xx errors → **atomically overwrite** target on same-day re-run (saving invalid payloads to `<target_path>.failed` for troubleshooting and removing stale `.failed` files on success). Structured logs + non-zero exit codes only in v1 (Gmail/Google Chat alerts deferred).
2. **Completed Part 1 — `data/` Directory Reorganization** (`data/prices/` and baked `data/dashboard_data.*` / `data/report_*.json` kept in place):
   * `data/sonnen/hourly/`: moved & ISO-renamed the 8 existing hourly CSVs (`sonnen_energy_data_2026-08-16.csv` … `sonnen_energy_data_2026-12-30.csv`).
   * `data/sonnen/daily/`: moved the 6 annual daily CSVs (`sonnen_energy_data_2021.csv` … `sonnen_energy_data_2026.csv`).
   * `data/eem/`: moved `eem-meter-readings-402520-2026-10-24-20-10-44-5195.csv` and `eem-yearly-costs-2024-2026.csv`.
   * `data/sma/`: moved `sunnyportal-sma-inverter-data-2026-10-24.csv`.
   * Updated all readers, CLIs, README, and tests (`multi_res.py`, `multi_year.py`, `solar_ingestor.py`, `tariff_audit.py`, `calculator_2025.py`, `calc_2025_roi.py`, `calc_30d_roi.py`, `tests/test_*.py`). Verified with `py -3.15 run_checks.py` (`64 passed, 1 skipped`, `0` critical flake8 errors).
3. **Completed Prerequisite — `feat/improve-gui` Merged & Rebased**:
   * `feature/sonnen-data-retrieval` is rebased cleanly on `main` @ `a45dba1`.
4. **Completed Prerequisite — Redacted `my.sonnen.de` Chrome DevTools Network Capture**:
   * Confirmed OAuth 2.0 Authorization Code + PKCE (`S256`) on `https://account.sonnen.de` (`/oauth/authorize` → Rails form `POST /users/sign_in` with CSRF `authenticity_token` → `POST /oauth/token`).
   * Confirmed JSON:API endpoints on `https://my-api.sonnen.de`: `GET /v1/users/me`, `GET /v1/users/{id}/sites?include=battery_systems&page[limit]=10&page[number]=1`, and `GET /v2/sites/{site_id}/statistics.csv` (`Authorization: Bearer <token>`, `filter[resolution]=1-hour`, 6 energy fields).
5. **Implemented Part 2 — Pure-HTTP Sonnen Cloud Client & Standalone CLI**:
   * Added `src/sonnen_cloud/__init__.py` and `src/sonnen_cloud/client.py` (OAuth2 PKCE `S256`, Rails CSRF parser, redirect-hop code extraction, JSON:API user/site discovery, `Europe/Stockholm` CET/CEST midnight windowing with Windows fallback, 7-column core CSV validation with optional `measurements_count`, `.failed` troubleshooting dump with auto-cleanup on success, exponential backoff retries on transient errors/5xx, atomic sibling temp-file write + same-day overwrite, zero secret logging).
   * Added standalone CLI `fetch_sonnen_data.py` (`--env-file`, `-o/--output-dir`, `--days`, `--start/--end`, `--run-date`, `--email`, `--password`, `--site-id`, `--timeout`, `--retries`, `-v/--verbose`; exit codes `0/1/2/3/4`).
   * Updated `.env.example` and `README.md`; added 12 offline mocked tests in `tests/test_sonnen_cloud.py` and 1 7-column ingestion test in `tests/test_multi_res.py`.
   * Relaxed dataset-size assertions in `test_dashboard_data.py`, `test_forecast_engine.py`, `test_multi_res.py`, and `test_multi_year.py` to monotonic lower bounds (`>=`) so future data ingestion never breaks tests.
6. **Live Verification & Full-Year 2026 Completion (`sonnen_energy_data_2027-01-01.csv` — Jan 1, 2027)**:
   * Live run `py -3.15 fetch_sonnen_data.py` succeeded (exit code `0`, `721` hourly rows `2026-12-02` → `2027-01-01`, `31,106` bytes saved to `data/sonnen/hourly/sonnen_energy_data_2027-01-01.csv`).
   * Appended complete 24-hour daily aggregates for `2026-12-30` and `2026-12-31` into `data/sonnen/daily/sonnen_energy_data_2026.csv` (**`365` days** — full year 2026 complete; **`2,191` total days** across `2021–2026`).
   * Re-baked `data/dashboard_data.json` & `data/dashboard_data.js` (`4,057` hours / `169` high-res days `2026-07-16` → `2026-12-31`):
     * **2026 Full Year**: `8,456.2 kWh` PV, `6,817.6 kWh` load, **`9,685.65 SEK`** total savings, **`+1,369.80 SEK`** battery marginal value.
     * **2021–2026 Cumulative**: **`72,345.65 SEK`** total savings (**`22.97%`** of `315,000 SEK` Net Capex recouped).
     * **169-Day Backtest Upside**: **`+280.95 SEK`** Oracle / **`+224.66 SEK`** Out-of-Sample Predictive / **`+505.53 SEK`** vs Raw Sonnen CT (`49` pre-charge days, `7` smart-hold days).

### B. Widescreen GUI Overhaul & Multi-Day High-Res Dispatch Explorer (`feat/improve-gui` — Nov 28 – Dec 30, 2026)
1. **Fluid Widescreen Dashboard Layout & Collapsible Panels (`index.html`, `style.css`, `app.js`)**:
   * Removed the `1680px` container cap in favor of a full-viewport fluid layout (`max-width: 100%`), re-ordered workspace sections so the **High-Resolution Dispatch & Price Comparison** panel sits first at `100%` width, followed by the **50/50 Financial ROI & 3-Way Baseline Charts**, **5 KPI Cards**, and **2-column side-by-side Shadow Advisor / Home Assistant sub-tables**.
   * Added a collapsible sticky control sidebar, individual panel minimize/expand toggles, a one-click **Focus Dispatch** mode, and a global **Animations: On/Off** setting (all persisted in `localStorage`).
2. **Multi-Day Span Explorer, Custom ISO Monday-First Calendar & Effective Price/Cost Comparison**:
   * Defaults to the latest available 24-hour window (`00:00–24:00`) with preset span buttons (`24h`, `48h`, `3D`, `7D`, `14D`, `30D`), full-span (`«` / `»`) and half-span (`‹` / `›`) navigation, `±1d` / `±1h` timestamp steppers, a custom **Days (`d`) + Hours (`h`)** span control with `24h ↔ 1d` rollover, a **Center Span on Timestamp (`±Half`)** mode, an editable `YYYY-MM-DD` date box with a dataset-aware **Monday–Sunday** calendar popover, and a live **`SPAN IN VIEW`** readout banner.
   * Added **Effective Price (`öre/kWh`)** and **Effective Cost (`SEK/h`)** curves alongside **Spot / Grid Price** with interactive toggles for **Metrics** and **Grid Buy Add-Ons** (`Energiskatt`, `EEM Transfer`, `Tibber Markup`, `25% Moms`), locked Y-axis bounds to prevent visual rescaling jumps, solid opaque tooltip color swatches, automatic **`⚡ Automatic Battery Care`** shaded bands/annotations, and Usable User SoC (`0–100% USOC`) calibration excluding BMS hardware reserve drift.

### C. Data Ingestion Update (`sonnen_energy_data_Sat_Dec_19_2026.csv` & `sonnen_energy_data_Wed_Dec_30_2026.csv` — Dec 30, 2026)
1. **High-Resolution Energy & Spot Price Expansion (`2026-07-16` through `2026-12-29`)**:
   * Ingested `data/sonnen_energy_data_Sat_Dec_19_2026.csv` (`2026-11-18` to `2026-12-18`) and `data/sonnen_energy_data_Wed_Dec_30_2026.csv` (`2026-11-29` to `2026-12-29`) with automatic timestamp deduplication, extending continuous high-resolution coverage from `134` days (`3,217` hours) to **`167` days (`4,009` hours)**.
   * Fetched and cached `3,233` 15-minute SE3 spot prices from ENTSO-E (`2026-11-28` to `2026-12-31`) in `data/prices/auto_SE3_20261128_20261231.json` and `data/prices/entsoe_SE3_20261128_20261231.json`, and merged into `data/prices/se3_prices_2026.json` (**`34,623`** total 2026 points covering through Dec 31, 2026).
   * Aggregated `33` new complete daily records (`2026-11-27` through `2026-12-29`) into `data/sonnen_energy_data_2026.csv` (**`363` days** in 2026 YTD; **`2,189` total days** across `2021–2026`).
   * Verified synthetic diurnal battery profile accuracy (`Actual System Net Cost` variance **`-0.08%` / `-1.83 SEK`** across `4,009` hours) and re-baked `data/dashboard_data.json` and `data/dashboard_data.js` (**`72,334.62 SEK`** cumulative savings, **`22.96%`** of `315,000 SEK` Net Capex recouped; `167`-day backtest upside **`+275.68 SEK`** Oracle / **`+219.85 SEK`** Out-of-Sample Predictive / **`+499.62 SEK`** vs Raw Sonnen CT across `48` pre-charge days and `7` smart-hold days).

### D. Milestone 7 (Phase 3.1): Home Assistant Custom Sensor Integration & Read-Only Shadow Telemetry Bridge
1. **Home Assistant Custom Sensor Models & Long-Term Statistics (`src/ha_integration/sensor_models.py`)**:
   * Built `HomeAssistantEntityPayload` and `HomeAssistantStatePackage` generating canonical Home Assistant REST API payloads (`POST /api/states/<entity_id>`) with `device_class`, `state_class` (`total_increasing` and `measurement`), and rich attributes.
   * Exposed **12 custom Home Assistant entities**:
     1. `sensor.mysunshine_shadow_action` (`GRID_PRECHARGE`, includes dynamic `target_power_watts`, `target_operating_mode`, `idempotency_key`, and 24-hour schedule `hourly_schedule_24h`)
     2. `sensor.mysunshine_target_power_watts` (dynamic hourly watt setpoint, eliminating hard-coded wattage)
     3. `sensor.mysunshine_breakeven_spot_ore` (`41.6 öre/kWh`, $\eta_{\text{rt}} = 76.8\%$ efficiency gate threshold)
     4. `sensor.mysunshine_expected_savings_sek` (`+9.65 SEK` shadow gain vs Default Self-Consumption)
     5. `sensor.mysunshine_recommended_precharge_kwh` (`12.43 kWh` during `03:00–05:00` night trough)
     6. `sensor.mysunshine_next_day_projected_bill_sek` (`17.67 SEK` vs `27.32 SEK` Default SC / `37.16 SEK` No Solar)
     7. `sensor.mysunshine_cumulative_savings_sek` (`72,247.07 SEK`, `state_class: total_increasing` for Home Assistant Long-Term Statistics)
     8. `sensor.mysunshine_capex_recouped_pct` (`22.94%` of `315,000 SEK` Net Capex recouped)
     9. `sensor.mysunshine_backtest_121d_upside_sek` (`+144.39 SEK` Oracle / `+109.05 SEK` Out-of-Sample Predictive / `+247.12 SEK` vs Raw Sonnen CT)
     10. `binary_sensor.mysunshine_efficiency_gate_passed` (`on`)
     11. `binary_sensor.mysunshine_env_active_control_opt_in` (`off` — Gate 1 authoritative Python environment opt-in mirror)
     12. `input_boolean.mysunshine_active_battery_control` (`off` — Gate 2 Home Assistant operator UI switch)

2. **Read-Only Shadow Telemetry Lock & Hardened Safety Executor Architecture (`SonnenSafetyActuationGate`, `HomeAssistantTelemetryBridge`)**:
   * **Read-Only Shadow Telemetry Scope (`M7_RELEASE_SHADOW_TELEMETRY_ONLY = True`)**: Milestone 7 performs **read-only shadow telemetry, no live Sonnen writes, and no live Sonnen hardware verification**.
   * **Zero Write-Capable Home Assistant `rest_command` Definitions**: Removed all write-capable `rest_command` entries from `configuration.yaml` and `automations.yaml`. Home Assistant is strictly an observer and Gate 2 UI controller.
   * **Canonical Command Registry & Centralized HA Gate Read-Back**: Validates candidate commands against an internal canonical command registry (no published executor tokens), requires fresh read-back synchronization of Gate 1 and Gate 2 from Home Assistant before any future live write, and enforces durable non-temp atomic disk persistence (`data/runtime/ha_executor_state.json`), SoC/power bounds, and bounded-retry verified fail-safe restoration to `EM_OperatingMode=2`.
   * **Strict UI Separation**: The dashboard's dry-run preview selector never alters the real gate status (`LOCKED_SHADOW_MODE_ONLY`) or entity states.

### E. Milestones 5.5 & 6 Summary (Previously Completed & Merged to `main`)
* **Milestone 5.5**: Full Day-1 (`2021–2026`, `2,189` days through Dec 29, 2026) historical ledger realizing **`72,334.62 SEK`** cumulative savings (**`22.96%`** of `315,000 SEK` Net Capex recouped) and **24/24 (100%)** exact integer SEK post-`Leverantörsbyte` EEM invoice matches.
* **Milestone 6**: Day-Ahead Forecaster, Shadow Mode Advisor ($\eta_{\text{rt}} = 76.8\%$ efficiency gate), and 167-day (`4,009`-hour) rolling backtest (`PV MAE = 3.63 kWh/day`, `Load MAE = 3.65 kWh/day`, `Bill MAE = 5.74 SEK/day`, `+219.85 SEK` out-of-sample predictive savings, `+275.68 SEK` oracle dispatch savings).

---

## 3. Next Prioritized Steps & Copy-Paste Session Prompt

### Next Prioritized Steps
1. **Commit Part 2 + Full-Year 2026 Data & Open PR (`feature/sonnen-data-retrieval` → `main`)**:
   * Commit the Sonnen Cloud CLI (`src/sonnen_cloud/`, `fetch_sonnen_data.py`), resilient test bounds, and full-year 2026 dataset (`sonnen_energy_data_2027-01-01.csv`, 365-day `sonnen_energy_data_2026.csv`, re-baked `dashboard_data.*`).
   * Optionally add a dedicated Python helper script to aggregate newly downloaded hourly CSVs into annual daily CSVs and re-bake dashboard data without ad-hoc command lines.
2. **Resume Hardware Phase 3 Roadmap (Milestones 7.5 → 8 → 9)**:
   * **Milestone 7.5 (`feat/m7.5-sonnen-live-read-probe`)**: Provision `SONNEN_API_TOKEN` & `HA_TOKEN`, run live `/api/v2/status` probe, and complete 7-day read-only Phase A telemetry burn-in.
   * **Milestone 8 (`feat/m8-supervised-precharge-staging`)**: Build `run_ha_shadow_sync.py` and run supervised Phase B/C pre-charge and fault-injection drills.
   * **Milestone 9 (`feat/m9-unattended-dispatch-daemon`)**: Unattended scheduled dispatch daemon & optional direct peak-discharge evaluation.

### Prompt for Next Session
```text
@HANDOVER.md @prd.md Review HANDOVER.md and prd.md. Verify live Sonnen Cloud download on feature/sonnen-data-retrieval or proceed with Milestone 7.5: Live Hardware Authentication, Sonnen /api/v2/status Schema Probe & 7-Day Read-Only Telemetry Burn-In Runner.
```

---

## 4. Environment & Validation Commands

* **Python Launcher (Sandbox-Safe)**:
  * `py -3.15` (invokes `C:\dev\Python315\python.exe` cleanly via `C:\Windows\py.exe`)
* **Mandatory Pre-Push Check**:
  ```bash
  py -3.15 run_checks.py
  ```
* **Test Suite**:
  ```bash
  py -3.15 -m pytest tests/ -v
  ```
* **Re-Bake Static Dashboard Package**:
  ```bash
  py -3.15 -m src.financial_engine.generate_dashboard_data
  ```
