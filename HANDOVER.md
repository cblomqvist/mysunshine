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

* **Active Phase**: GUI Widescreen Overhaul, Multi-Day High-Res Dispatch Explorer & Dec 30 Data Ingestion (**Completed on `feat/improve-gui` — Data Updated through Dec 29, 2026**)
* **Current Branch**: `feat/improve-gui`
* **Pre-Push Validation State**: **100% Green** (`64 passed, 1 hardware test skipped` across `65 collected tests`, PyYAML syntax validation passing with zero write-capable Sonnen `rest_command` definitions, 0 flake8 errors).

---

## 2. Completed Work Summary (GUI Overhaul, Dec 30 Data Update & Milestones 5.5–7)

### A. Widescreen GUI Overhaul & Multi-Day High-Res Dispatch Explorer (`feat/improve-gui` — Nov 28 – Dec 30, 2026)
1. **Fluid Widescreen Dashboard Layout & Collapsible Panels (`index.html`, `style.css`, `app.js`)**:
   * Removed the `1680px` container cap in favor of a full-viewport fluid layout (`max-width: 100%`), re-ordered workspace sections so the **High-Resolution Dispatch & Price Comparison** panel sits first at `100%` width, followed by the **50/50 Financial ROI & 3-Way Baseline Charts**, **5 KPI Cards**, and **2-column side-by-side Shadow Advisor / Home Assistant sub-tables**.
   * Added a collapsible sticky control sidebar, individual panel minimize/expand toggles, a one-click **Focus Dispatch** mode, and a global **Animations: On/Off** setting (all persisted in `localStorage`).
2. **Multi-Day Span Explorer, Custom ISO Monday-First Calendar & Effective Price/Cost Comparison**:
   * Defaults to the latest available 24-hour window (`00:00–24:00`) with preset span buttons (`24h`, `48h`, `3D`, `7D`, `14D`, `30D`), full-span (`«` / `»`) and half-span (`‹` / `›`) navigation, `±1d` / `±1h` timestamp steppers, a custom **Days (`d`) + Hours (`h`)** span control with `24h ↔ 1d` rollover, a **Center Span on Timestamp (`±Half`)** mode, an editable `YYYY-MM-DD` date box with a dataset-aware **Monday–Sunday** calendar popover, and a live **`SPAN IN VIEW`** readout banner.
   * Added **Effective Price (`öre/kWh`)** and **Effective Cost (`SEK/h`)** curves alongside **Spot / Grid Price** with interactive toggles for **Metrics** and **Grid Buy Add-Ons** (`Energiskatt`, `EEM Transfer`, `Tibber Markup`, `25% Moms`), locked Y-axis bounds to prevent visual rescaling jumps, solid opaque tooltip color swatches, automatic **`⚡ Automatic Battery Care`** shaded bands/annotations, and Usable User SoC (`0–100% USOC`) calibration excluding BMS hardware reserve drift.

### B. Data Ingestion Update (`sonnen_energy_data_Sat_Dec_19_2026.csv` & `sonnen_energy_data_Wed_Dec_30_2026.csv` — Dec 30, 2026)
1. **High-Resolution Energy & Spot Price Expansion (`2026-07-16` through `2026-12-29`)**:
   * Ingested `data/sonnen_energy_data_Sat_Dec_19_2026.csv` (`2026-11-18` to `2026-12-18`) and `data/sonnen_energy_data_Wed_Dec_30_2026.csv` (`2026-11-29` to `2026-12-29`) with automatic timestamp deduplication, extending continuous high-resolution coverage from `134` days (`3,217` hours) to **`167` days (`4,009` hours)**.
   * Fetched and cached `3,233` 15-minute SE3 spot prices from ENTSO-E (`2026-11-28` to `2026-12-31`) in `data/prices/auto_SE3_20261128_20261231.json` and `data/prices/entsoe_SE3_20261128_20261231.json`, and merged into `data/prices/se3_prices_2026.json` (**`34,623`** total 2026 points covering through Dec 31, 2026).
   * Aggregated `33` new complete daily records (`2026-11-27` through `2026-12-29`) into `data/sonnen_energy_data_2026.csv` (**`363` days** in 2026 YTD; **`2,189` total days** across `2021–2026`).
   * Verified synthetic diurnal battery profile accuracy (`Actual System Net Cost` variance **`-0.08%` / `-1.83 SEK`** across `4,009` hours) and re-baked `data/dashboard_data.json` and `data/dashboard_data.js` (**`72,334.62 SEK`** cumulative savings, **`22.96%`** of `315,000 SEK` Net Capex recouped; `167`-day backtest upside **`+275.68 SEK`** Oracle / **`+219.85 SEK`** Out-of-Sample Predictive / **`+499.62 SEK`** vs Raw Sonnen CT across `48` pre-charge days and `7` smart-hold days).

### C. Milestone 7 (Phase 3.1): Home Assistant Custom Sensor Integration & Read-Only Shadow Telemetry Bridge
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

### D. Milestones 5.5 & 6 Summary (Previously Completed & Merged to `main`)
* **Milestone 5.5**: Full Day-1 (`2021–2026`, `2,189` days through Dec 29, 2026) historical ledger realizing **`72,334.62 SEK`** cumulative savings (**`22.96%`** of `315,000 SEK` Net Capex recouped) and **24/24 (100%)** exact integer SEK post-`Leverantörsbyte` EEM invoice matches.
* **Milestone 6**: Day-Ahead Forecaster, Shadow Mode Advisor ($\eta_{\text{rt}} = 76.8\%$ efficiency gate), and 167-day (`4,009`-hour) rolling backtest (`PV MAE = 3.63 kWh/day`, `Load MAE = 3.65 kWh/day`, `Bill MAE = 5.74 SEK/day`, `+219.85 SEK` out-of-sample predictive savings, `+275.68 SEK` oracle dispatch savings).

---

## 3. Next Prioritized Steps & Copy-Paste Session Prompt

### Next Prioritized Steps
1. **Commit Dec 30 Data Ingestion, Push & Merge PR for `feat/improve-gui` $\rightarrow$ `main`**:
   * Deploys the fluid widescreen GUI layout, collapsible panels, multi-day High-Res Dispatch & Price/Cost Explorer, Automatic Battery Care detection, Usable User SoC (`USOC`) calibration, and expanded 167-day (`4,009`-hour) high-res dataset through `2026-12-29` to GitHub Pages.
2. **Phase 3.2 (Milestone 7.5): Live Hardware Authentication & 7-Day Read-Only Telemetry Burn-In (`feat/m7.5-sonnen-live-read-probe`)**:
   * Provision real `SONNEN_API_TOKEN` from `http://192.168.3.125` and `HA_TOKEN` from `http://192.168.3.138:8123`, run `TestLiveSonnenHardwareStaging` (`MYSUNSHINE_RUN_LIVE_HARDWARE_TESTS=true`), verify `/api/v2/status` schema and firmware watchdog behavior, and run a 7-day read-only Phase A telemetry burn-in.
3. **Phase 3.3 (Milestone 8): Supervised Single-Window Night Pre-Charge & Fail-Safe Staging (`feat/m8-supervised-precharge-staging`)**:
   * Build `run_ha_shadow_sync.py` with watchdog heartbeat refreshes and execute supervised Phase B (`GRID_PRECHARGE` & `< 15 s` Mode 2 restore) and Phase C (fault-injection latch drill) on the physical SonnenBatterie 10.
4. **Phase 3.4 (Milestone 9): Unattended Scheduled Dispatch Daemon & Optional Direct Peak-Discharge Evaluation (`feat/m9-unattended-dispatch-daemon`)**.

### Prompt for Next Session
```text
@HANDOVER.md @prd.md Review HANDOVER.md and prd.md. Proceed with Milestone 7.5: Live Hardware Authentication, Sonnen /api/v2/status Schema Probe & 7-Day Read-Only Telemetry Burn-In Runner.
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
