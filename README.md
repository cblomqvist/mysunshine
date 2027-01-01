# MySunshine ☀️🔋

A comprehensive system and interactive web application to track, simulate, and calculate the actual financial return on investment (ROI) for a household solar panel and home battery system in Sweden (SE3), with support for dynamic spot pricing, Swedish tariffs, multi-resolution timestamp matching, 25-year cash flow projections, and high-resolution hourly dispatch overlays.

🚀 **Live Interactive Web Dashboard**: [**https://cblomqvist.github.io/mysunshine/**](https://cblomqvist.github.io/mysunshine/)

## Features & Modules

- **Interactive Glassmorphic Web Dashboard** (`index.html`, `app.js`, `style.css`):
  - **4.1 KPI Cards & Radial Progress Ring**: Real-time calculated total savings (SEK), animated SVG % Capex recouped ring, payback period in years, SonnenBatterie 10 marginal value, and avoided CO₂.
  - **4.2 Cumulative Payback S-Curve Chart**: 25-Year cash flow curve with dynamic break-even indicator.
  - **4.3 3-Way Baseline Bar Chart**: Side-by-side monthly cost breakdown comparing No Solar (Grey) vs. Solar Only (Amber) vs. Actual System (Teal).
  - **4.4 Hourly Dispatch & Spot Price Overlay Chart**: 24h interactive dispatch viewer comparing Solar PV generation, Household Load, Battery SoC, and dynamic SE3 spot prices with a multi-day selector (Peak Solar Day, High Volatility Day, Cloudy Day).
  - **4.5 Dynamic Swedish Tariff Controls & Financial Ledgers**: Client-side recalculations with Net Capex & *Grön Teknik* deduction toggles, 60 öre/kWh *skattereduktion*, energy tax, and inflation sliders across 2025 monthly, 25-year, and 30-day estimation variance tables.
- **Automated GitHub Pages Continuous Deployment (CD)** (`.github/workflows/deploy.yml`):
  - Automatically bakes consolidated static datasets and deploys the dashboard to GitHub Pages on merge to `main`.
- **Modular Electricity Spot Price Engine** (`src/price_providers`):
  - Fetches and caches historical hourly and 15-minute spot prices for SE3 from ENTSO-E, Tibber, Elering, and Elprisetjustnu.
- **Swedish Tariff & Tax Engine** (`src/financial_engine/tariff.py`):
  - Models *energiskatt*, EEM *överföringsavgift*, Tibber markups, 25% *moms*, EEM *nätnytta*, and 60 öre/kWh *skattereduktion för mikroproduktion*.
- **3-Way Baseline Financial Engine** (`src/financial_engine/baseline.py`):
  - Simulates Baseline 1 (No Solar/Battery), Baseline 2 (Solar Only), and Actual System (Solar + SonnenBatterie 10) to isolate marginal battery contribution.
- **2025 Full-Year Historical ROI Engine** (`src/financial_engine/calculator_2025.py`):
  - Full-year daily-to-monthly financial ledger, Capex payback timeline, and ROI metrics.
- **High-Resolution 30-Day & Multi-Resolution Engine** (`src/financial_engine/multi_res.py`, `src/financial_engine/analyzer_30d.py`):
  - Ingests 744+ hours of granular Sonnen data, aligns with 15-minute / quarterly spot prices, and benchmarks precision against daily-averaged estimations.
- **Next-Day Forecasting & Shadow Mode Arbitrage Advisor** (`src/forecast_engine/`):
  - Predicts next-day hourly solar PV generation and household load, evaluates the $\eta_{\text{rt}} = 76.8\%$ round-trip efficiency gate against SE3 day-ahead spot prices, and benchmarks shadow recommendations across a 121-day (`2,905`-hour) continuous backtest.
- **Home Assistant Read-Only Shadow Telemetry Bridge (Milestone 7)** (`src/ha_integration/`):
  - Exposes 12 custom Home Assistant entities (`sensor.mysunshine_shadow_action`, `sensor.mysunshine_target_power_watts`, `sensor.mysunshine_breakeven_spot_ore`, Long-Term Statistics ROI sensors, and observer-only YAML blueprints).
  - **Explicit Milestone 7 Scope**: Operates strictly as **read-only shadow telemetry with no live Sonnen writes (`M7_RELEASE_SHADOW_TELEMETRY_ONLY = True`) and no live Sonnen hardware verification** (64 offline/mocked tests passed, 1 live hardware test skipped across 65 collected tests until a real `SONNEN_API_TOKEN` is provisioned in Milestone 7.5).

## Web Dashboard & CLI Utilities

### 1. View Web Dashboard Locally
```bash
# Bake latest static data package
python -m src.financial_engine.generate_dashboard_data

# Start local server
python -m http.server 8000
# Open http://localhost:8000 in your browser
```

### 2. Fetch & Inspect Spot Prices
```bash
python fetch_prices.py --start 2025-01-01 --end 2025-12-31 --zone SE3 -o data/prices/se3_prices_2025.json
```

### 3. Full-Year 2025 ROI Calculator
```bash
python calc_2025_roi.py --capex 112400 --output data/report_2025.json
```

### 4. High-Resolution 30-Day Analyzer & Variance Benchmark
```bash
python calc_30d_roi.py --data data/sonnen/hourly/sonnen_energy_data_2026-08-16.csv --output data/report_30d_2026.json
```

### 5. Download Rolling 30-Day Sonnen Cloud Hourly Energy CSV
Set `SONNEN_CLOUD_EMAIL` and `SONNEN_CLOUD_PASSWORD` in `.env` (or environment variables), then run:
```bash
# Default: saves sonnen_energy_data_YYYY-MM-DD.csv to data/sonnen/hourly/
python fetch_sonnen_data.py

# Custom output directory and rolling window (suitable for cron / systemd / Task Scheduler)
python fetch_sonnen_data.py --output-dir /path/to/archive --days 30
```
Exit codes: `0` success, `1` network/API error, `2` config/missing credentials, `3` auth failure, `4` CSV validation failure.

## Running Tests & Pre-Push Validation

### Run Linting & Test Suite (Pre-Push Check)
```bash
# Run full lint + pytest checks
python run_checks.py

# Install automatic Git pre-push hook
python run_checks.py --install-hook
```

### Run Tests Directly
```bash
python -m pytest
```
