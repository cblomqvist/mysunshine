"""Unit and integration tests for Multi-Resolution Matching & High-Resolution Analyzer."""

import os
from datetime import datetime, timezone, timedelta
import pytest

from src.financial_engine import (
    HighResAnalyzer,
    HourlyEnergyRecord,
    MatchedHourlyInterval,
    ResolutionMatcher,
    SonnenHourlyIngestor,
    SwedishTariff,
    TariffConfig,
)
from src.price_providers.base import PricePoint


@pytest.fixture
def sample_tariff():
    """Default tariff with skattereduktion enabled."""
    return SwedishTariff(
        TariffConfig(
            energiskatt_sek_per_kwh=0.428,
            eem_transfer_fee_sek_per_kwh=0.176,
            tibber_markup_sek_per_kwh=0.020,
            moms_rate=0.25,
            eem_grid_benefit_sek_per_kwh=0.080,
            tax_reduction_sek_per_kwh=0.600,
            enable_tax_reduction=True,
            tibber_monthly_fee_sek=49.0,
            eem_monthly_fee_sek=0.0,
        )
    )


class TestSonnenHourlyIngestor:
    """Test suite for Sonnen hourly CSV parsing."""

    def test_parse_30d_csv(self):
        csv_path = "data/sonnen/hourly/sonnen_energy_data_2026-08-16.csv"
        if not os.path.exists(csv_path):
            pytest.skip(f"{csv_path} not found")

        records = SonnenHourlyIngestor.parse_csv(csv_path)
        assert len(records) == 744  # 31 days * 24 hours

        first = records[0]
        assert first.timestamp.isoformat().startswith("2026-07-16T00:00:00")
        assert first.produced_kwh >= 0.0
        assert first.consumed_kwh >= 0.0
        assert first.measurements_count == 60

        last = records[-1]
        assert last.timestamp.isoformat().startswith("2026-08-15T23:00:00")

    def test_parse_multiple_overlapping_csvs(self):
        csv_aug = "data/sonnen/hourly/sonnen_energy_data_2026-08-16.csv"
        csv_sep = "data/sonnen/hourly/sonnen_energy_data_2026-09-08.csv"
        if not (os.path.exists(csv_aug) and os.path.exists(csv_sep)):
            pytest.skip("Test CSV files not present")

        records_aug = SonnenHourlyIngestor.parse_csv(csv_aug)
        records_sep = SonnenHourlyIngestor.parse_csv(csv_sep)
        assert len(records_aug) == 744
        assert len(records_sep) == 744

        # Parse both together with deduplication
        merged = SonnenHourlyIngestor.parse_csvs([csv_aug, csv_sep])
        # From 2026-07-16 00:00:00 to 2026-09-07 23:00:00 = 54 days (1296 hours)
        assert len(merged) == 1296
        assert len(merged) < (len(records_aug) + len(records_sep))  # Successfully eliminated overlap

        # Verify strict timestamp ordering and uniqueness
        for i in range(len(merged) - 1):
            assert merged[i].timestamp < merged[i + 1].timestamp

    def test_find_hourly_files(self):
        files = SonnenHourlyIngestor.find_hourly_files("data")
        assert len(files) >= 2
        # Ensure yearly files (e.g. sonnen_energy_data_2024.csv) are excluded
        for f in files:
            basename = os.path.basename(f)
            assert basename.startswith("sonnen_energy_data_")
            suffix = basename.replace("sonnen_energy_data_", "").replace(".csv", "")
            assert not (suffix.isdigit() and len(suffix) == 4)

    def test_parse_directory(self):
        records = SonnenHourlyIngestor.parse_directory("data")
        assert len(records) >= 1296

    def test_parse_7col_cloud_v2_csv(self, tmp_path):
        csv_path = tmp_path / "sonnen_energy_data_2027-01-01.csv"
        csv_path.write_text(
            "timestamp,produced_energy,consumed_energy,battery_charged_energy,"
            "battery_discharged_energy,grid_feedin_energy,grid_purchase_energy\n"
            "2026-12-02T00:00:00+01:00,0,469,0,0,0,467\n"
            "2026-12-02T01:00:00+01:00,2,442,0,0,0,440\n",
            encoding="utf-8",
        )
        records = SonnenHourlyIngestor.parse_csv(str(csv_path))
        assert len(records) == 2
        assert records[0].measurements_count == 60
        assert pytest.approx(records[0].consumed_kwh, 1e-6) == 0.469
        assert pytest.approx(records[0].grid_purchase_kwh, 1e-6) == 0.467
        assert records[1].measurements_count == 60
        assert pytest.approx(records[1].produced_kwh, 1e-6) == 0.002

    def test_file_not_found(self):
        with pytest.raises(FileNotFoundError):
            SonnenHourlyIngestor.parse_csv("non_existent_file.csv")


class TestResolutionMatcher:
    """Test suite for multi-resolution matching between energy and spot prices."""

    def test_match_60min_prices(self):
        t0 = datetime(2026, 7, 16, 10, 0, tzinfo=timezone.utc)
        energy_rec = HourlyEnergyRecord(
            timestamp=t0,
            measurements_count=60,
            produced_kwh=5.0,
            consumed_kwh=1.0,
            battery_charged_kwh=2.0,
            battery_discharged_kwh=0.0,
            grid_feedin_kwh=2.0,
            grid_purchase_kwh=0.0,
        )
        price_pt = PricePoint(
            timestamp=t0,
            price_eur_mwh=50.0,
            price_sek_kwh=0.55,
            bidding_zone="SE3",
            resolution_minutes=60,
            provider="ENTSO-E",
        )

        matched = ResolutionMatcher.match_hourly_energy_with_prices(
            [energy_rec], [price_pt]
        )
        assert len(matched) == 1
        assert matched[0].spot_price_sek_kwh == 0.55
        assert matched[0].price_resolution_minutes == 60

    def test_match_15min_quarterly_prices(self):
        # 1-hour energy starting at 10:00 UTC
        t0 = datetime(2026, 7, 16, 10, 0, tzinfo=timezone.utc)
        energy_rec = HourlyEnergyRecord(
            timestamp=t0,
            measurements_count=60,
            produced_kwh=4.0,
            consumed_kwh=1.0,
            battery_charged_kwh=0.0,
            battery_discharged_kwh=0.0,
            grid_feedin_kwh=3.0,
            grid_purchase_kwh=0.0,
        )

        # 4 quarters with distinct prices: 0.40, 0.50, 0.60, 0.70 (Mean = 0.55 SEK/kWh)
        quarters = [
            PricePoint(
                timestamp=t0 + timedelta(minutes=15 * i),
                price_eur_mwh=40.0 + 10.0 * i,
                price_sek_kwh=0.40 + 0.10 * i,
                bidding_zone="SE3",
                resolution_minutes=15,
                provider="ENTSO-E",
            )
            for i in range(4)
        ]

        matched = ResolutionMatcher.match_hourly_energy_with_prices(
            [energy_rec], quarters
        )
        assert len(matched) == 1
        assert matched[0].price_resolution_minutes == 15
        assert len(matched[0].quarterly_prices_sek_kwh) == 4
        assert pytest.approx(matched[0].spot_price_sek_kwh, 0.0001) == 0.55
        assert pytest.approx(matched[0].spot_price_eur_mwh, 0.0001) == 55.0

    def test_timezone_normalization(self):
        # Energy in Swedish CEST (+02:00) at 12:00:00+02:00 (which is 10:00:00 UTC)
        cest_tz = timezone(timedelta(hours=2))
        t_cest = datetime(2026, 7, 16, 12, 0, tzinfo=cest_tz)
        t_utc = datetime(2026, 7, 16, 10, 0, tzinfo=timezone.utc)

        energy_rec = HourlyEnergyRecord(
            timestamp=t_cest,
            measurements_count=60,
            produced_kwh=6.0,
            consumed_kwh=2.0,
            battery_charged_kwh=1.0,
            battery_discharged_kwh=0.0,
            grid_feedin_kwh=3.0,
            grid_purchase_kwh=0.0,
        )
        price_pt = PricePoint(
            timestamp=t_utc,
            price_eur_mwh=60.0,
            price_sek_kwh=0.68,
            bidding_zone="SE3",
            resolution_minutes=60,
            provider="ENTSO-E",
        )

        matched = ResolutionMatcher.match_hourly_energy_with_prices(
            [energy_rec], [price_pt]
        )
        assert len(matched) == 1
        assert matched[0].spot_price_sek_kwh == 0.68

    def test_fallback_price_when_no_match(self):
        t0 = datetime(2026, 7, 16, 10, 0, tzinfo=timezone.utc)
        energy_rec = HourlyEnergyRecord(
            timestamp=t0,
            measurements_count=60,
            produced_kwh=1.0,
            consumed_kwh=1.0,
            battery_charged_kwh=0.0,
            battery_discharged_kwh=0.0,
            grid_feedin_kwh=0.0,
            grid_purchase_kwh=0.0,
        )
        matched = ResolutionMatcher.match_hourly_energy_with_prices(
            [energy_rec], [], default_spot_price_sek=0.75
        )
        assert len(matched) == 1
        assert matched[0].spot_price_sek_kwh == 0.75
        assert matched[0].provider == "Fallback"


class TestHighResAnalyzer:
    """Test suite for HighResAnalyzer 3-way baseline and variance calculation."""

    def test_high_res_baseline_math(self, sample_tariff):
        analyzer = HighResAnalyzer(tariff=sample_tariff)

        t0 = datetime(2026, 7, 16, 12, 0, tzinfo=timezone.utc)
        # Hour 1: High Solar, Low Load
        rec1 = HourlyEnergyRecord(
            timestamp=t0,
            measurements_count=60,
            produced_kwh=5.0,
            consumed_kwh=1.0,
            battery_charged_kwh=2.0,
            battery_discharged_kwh=0.0,
            grid_feedin_kwh=2.0,
            grid_purchase_kwh=0.0,
        )
        # Hour 2: Zero Solar, Evening Load
        rec2 = HourlyEnergyRecord(
            timestamp=t0 + timedelta(hours=8),
            measurements_count=60,
            produced_kwh=0.0,
            consumed_kwh=2.0,
            battery_charged_kwh=0.0,
            battery_discharged_kwh=1.5,
            grid_feedin_kwh=0.0,
            grid_purchase_kwh=0.5,
        )

        int1 = MatchedHourlyInterval(
            energy=rec1,
            spot_price_sek_kwh=0.50,
            spot_price_eur_mwh=50.0,
            price_resolution_minutes=60,
        )
        int2 = MatchedHourlyInterval(
            energy=rec2,
            spot_price_sek_kwh=1.00,
            spot_price_eur_mwh=100.0,
            price_resolution_minutes=60,
        )

        report = analyzer.analyze_matched_intervals([int1, int2])

        # B1: Total load = 1.0 + 2.0 = 3.0 kWh
        # Hour 1: import price = (0.50+0.428+0.176+0.02)*1.25 = 1.124 * 1.25 = 1.405 SEK
        # Hour 2: import price = (1.00+0.428+0.176+0.02)*1.25 = 1.624 * 1.25 = 2.030 SEK * 2 = 4.06 SEK
        # Total B1 imp cost = 1.405 + 4.06 = 5.465 SEK
        assert pytest.approx(report.baseline_no_solar.import_cost_sek, 0.001) == 5.465

        # B2:
        # Hour 1: PV 5.0, Load 1.0 -> self_cons = 1.0, export = 4.0 at 0.50 SEK
        # In 2026, skattereduktion is abolished:
        # Export rev = 4.0 * (0.50 + 0.08) = 4.0 * 0.58 = 2.32 SEK. Import cost = 0.
        # Hour 2: PV 0.0, Load 2.0 -> self_cons = 0.0, export = 0, import = 2.0 at 1.00 SEK -> 4.06 SEK.
        assert pytest.approx(report.baseline_solar_only.import_cost_sek, 0.001) == 4.06
        assert pytest.approx(report.baseline_solar_only.export_revenue_sek, 0.001) == 2.32

        # Actual:
        # Hour 1: Import 0, Export 2.0 -> Export rev = 2.0 * 0.58 = 1.16 SEK
        # Hour 2: Import 0.5 at 1.00 SEK -> 0.5 * 2.03 = 1.015 SEK, Export 0.
        assert pytest.approx(report.actual_system.import_cost_sek, 0.001) == 1.015
        assert pytest.approx(report.actual_system.export_revenue_sek, 0.001) == 1.16

        # Savings
        assert report.total_savings_sek == report.baseline_no_solar.net_cost_sek - report.actual_system.net_cost_sek
        assert report.battery_marginal_value_sek == report.total_savings_sek - report.solar_contribution_sek

    def test_diurnal_weights_sum_to_one(self):
        """Verify that diurnal residential load, solar, and battery profile weights sum strictly to 1.0."""
        from src.financial_engine.baseline import (
            BaselineEngine,
            DEFAULT_DIURNAL_LOAD_WEIGHTS,
            DEFAULT_DIURNAL_SOLAR_WEIGHTS,
            DEFAULT_DIURNAL_BATTERY_IMPORT_WEIGHTS,
            DEFAULT_DIURNAL_BATTERY_ACTIVE_IMPORT_WEIGHTS,
            DEFAULT_DIURNAL_BATTERY_LOW_SOLAR_IMPORT_WEIGHTS,
            DEFAULT_DIURNAL_BATTERY_EXPORT_WEIGHTS,
            DEFAULT_DIURNAL_NIGHT_GRID_CHARGE_WEIGHTS,
            DEFAULT_DIURNAL_BATTERY_CHARGE_WEIGHTS,
            DEFAULT_DIURNAL_BATTERY_DISCHARGE_WEIGHTS,
        )
        for weights in (
            DEFAULT_DIURNAL_LOAD_WEIGHTS,
            DEFAULT_DIURNAL_SOLAR_WEIGHTS,
            DEFAULT_DIURNAL_BATTERY_IMPORT_WEIGHTS,
            DEFAULT_DIURNAL_BATTERY_ACTIVE_IMPORT_WEIGHTS,
            DEFAULT_DIURNAL_BATTERY_LOW_SOLAR_IMPORT_WEIGHTS,
            DEFAULT_DIURNAL_BATTERY_EXPORT_WEIGHTS,
            DEFAULT_DIURNAL_NIGHT_GRID_CHARGE_WEIGHTS,
            DEFAULT_DIURNAL_BATTERY_CHARGE_WEIGHTS,
            DEFAULT_DIURNAL_BATTERY_DISCHARGE_WEIGHTS,
        ):
            assert len(weights) == 24
            assert pytest.approx(sum(weights), 1e-6) == 1.0

        engine = BaselineEngine()
        for n_h in (23, 24, 25):
            imp_h, exp_h = engine.disaggregate_daily_actual_battery(
                daily_consumed_kwh=20.0,
                daily_produced_kwh=10.0,
                actual_imported_kwh=15.0,
                actual_exported_kwh=4.0,
                battery_charged_kwh=12.0,
                battery_discharged_kwh=8.0,
                hours_count=n_h,
            )
            assert len(imp_h) == n_h
            assert len(exp_h) == n_h
            assert pytest.approx(sum(imp_h), 1e-6) == 15.0
            assert pytest.approx(sum(exp_h), 1e-6) == 4.0

    def test_calibrate_diurnal_profiles_and_121d_variance(self, sample_tariff):
        """Verify empirical diurnal calibration on 4,009-hour dataset and <1% Actual Net Cost variance."""
        records = SonnenHourlyIngestor.parse_directory("data")
        assert len(records) >= 4009
        profiles = SonnenHourlyIngestor.calibrate_diurnal_profiles(records)
        for key in (
            "load_weights",
            "solar_weights",
            "battery_import_weights",
            "battery_active_import_weights",
            "battery_low_solar_import_weights",
            "battery_export_weights",
            "battery_charge_weights",
            "battery_discharge_weights",
        ):
            assert len(profiles[key]) == 24
            assert pytest.approx(sum(profiles[key]), 1e-6) == 1.0

        prices = ResolutionMatcher.load_prices_from_json("data/prices/se3_prices_2026.json")
        matched = ResolutionMatcher.match_hourly_energy_with_prices(records, prices)
        analyzer = HighResAnalyzer(tariff=sample_tariff)
        report = analyzer.analyze_matched_intervals(matched)

        act_metric = next(
            m for m in report.synthetic_weighted_variance.metrics if m.metric_name == "Actual System Net Cost"
        )
        assert abs(act_metric.percentage_error) < 1.0
        assert abs(act_metric.delta_sek) < 5.0

    def test_full_30d_analysis(self, sample_tariff):
        csv_path = "data/sonnen/hourly/sonnen_energy_data_2026-08-16.csv"
        price_json = "data/prices/auto_SE3_20260716_20260816.json"
        if not (os.path.exists(csv_path) and os.path.exists(price_json)):
            pytest.skip("Test data files not present")

        analyzer = HighResAnalyzer(tariff=sample_tariff)
        report = analyzer.analyze_file(csv_path, price_json)

        assert report.total_hours == 744
        assert pytest.approx(report.battery_roundtrip_efficiency_pct, 0.1) == 76.7
        assert report.daily_averaged_variance is not None
        assert report.synthetic_weighted_variance is not None
        assert len(report.daily_averaged_variance.metrics) == 6

        # Check serialization
        d = report.to_dict()
        assert d["period"]["total_hours"] == 744
        assert "financial_summary_sek" in d
        assert "variance_benchmarks" in d
