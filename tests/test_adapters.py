import json
from datetime import timedelta
from pathlib import Path

import pytest

from tracecarbon.adapters import (
    ADAPTER_REGISTRY,
    PARSERS,
    AdapterError,
    ImportOptions,
    adapter_info,
    codecarbon,
    generic_json,
    kepler,
    powerjoular,
    scaphandre,
    synthetic,
)
from tracecarbon.schemas import EvidenceClass, MeasurementType

CODECARBON_CSV = """timestamp,project_name,run_id,duration,emissions,emissions_rate,energy_consumed,cpu_energy,gpu_energy,ram_energy,country_name,region,cloud_provider,os,codecarbon_version,tracking_mode,cpu_model
2026-03-01T12:00:00+00:00,checkout,run-1,600,12.5,0.02,0.05,0.03,0.01,0.01,India,ap-south-1,,linux,3.3.3,machine,Test CPU
2026-03-01T12:10:00,checkout,run-2,300,6.0,0.02,,0.02,0.005,0.005,India,,,linux,3.3.3,process,Test CPU
"""

OPTS = ImportOptions(
    host_name="demo-host", container_id="ctr-1", service_name="storefront", source_file="emissions.csv"
)


# ---------------------------------------------------------------------------
# registry
# ---------------------------------------------------------------------------


def test_registry_lists_available_and_planned_with_licenses():
    ids = {a["id"] for a in adapter_info()}
    assert {
        "codecarbon-csv",
        "powerjoular-csv",
        "kepler-prometheus",
        "scaphandre-prometheus",
        "scaphandre-json",
        "generic-json",
        "green-metrics-tool-export",
    } <= ids
    planned = {a["id"] for a in adapter_info() if a["status"] == "planned"}
    assert "green-metrics-tool-export" not in planned
    assert "spanergy" in planned
    assert "scaphandre-prometheus" not in planned
    assert set(PARSERS) == {
        "codecarbon-csv",
        "kepler-prometheus",
        "powerjoular-csv",
        "scaphandre-prometheus",
        "scaphandre-json",
        "generic-json",
        "green-metrics-tool-export",
    }
    for item in adapter_info():
        assert item["license"]
        assert item["limitations"]
        assert item["source_version_checked"]
    # AGPL upstream tool must carry an explicit warning in the registry
    gmt = ADAPTER_REGISTRY["green-metrics-tool-export"]
    assert "AGPL" in gmt.license
    assert any("AGPL" in lim for lim in gmt.limitations)
    pj = ADAPTER_REGISTRY["powerjoular-csv"]
    assert "GPL-3.0" in pj.license
    assert "no PowerJoular code" in pj.license


def test_every_available_adapter_sample_command_imports_with_its_own_id():
    available = [a for a in adapter_info() if a["status"] == "available"]
    assert {a["id"] for a in available} == set(PARSERS)
    for item in available:
        command = item["sample_command"]
        assert command, item["id"]
        assert command.startswith(f"tracecarbon import {item['id']} "), (item["id"], command)


# ---------------------------------------------------------------------------
# Green Metrics Tool


GMT = "green-metrics-tool-export"
GMT_SAMPLE = Path(__file__).resolve().parents[1] / "examples/green-metrics-tool/runtime.json"
MACHINE = "psu_energy_ac_mcp_machine"
CONTAINER = "psu_energy_cgroup_container"


def test_gmt_fixture_is_synthetic_and_keeps_scopes_separate():
    text = GMT_SAMPLE.read_text()
    options = ImportOptions(host_name="test-host", source_file="runtime.json")
    machine, container = PARSERS[GMT](text, options)
    assert machine.evidence_class == container.evidence_class == EvidenceClass.synthetic
    assert not machine.direct_measurement and not container.direct_measurement
    assert machine.target.host_name == container.target.host_name == "test-host"
    assert machine.target.container_name is None
    assert container.target.container_name == "api"
    assert machine.value == 45_000_000 and machine.unit == "uJ"
    assert machine.normalized_value == 45 and container.normalized_value == 12
    assert machine.period_start.isoformat() == "2026-03-01T12:00:00+00:00"
    assert machine.duration_seconds() == container.duration_seconds() == 10
    assert container.raw_reference.source_file == "runtime.json"
    assert container.raw_reference.extra["metric"] == CONTAINER
    assert machine.raw_reference.extra["detail_name"] == "[MACHINE]"
    assert machine.observation_id != container.observation_id
    assert machine.quality.limitations and container.quality.limitations


def test_gmt_classifies_by_provider_and_ignores_other_phases():
    data = json.loads(GMT_SAMPLE.read_text())
    del data["synthetic"]
    phases = data["phase_stats"]["data"]
    phases["[BASELINE]"] = phases["[RUNTIME]"]
    opts = ImportOptions(host_id="host-1")
    machine, container = PARSERS[GMT](json.dumps(data), opts)
    assert machine.direct_measurement and machine.evidence_class == EvidenceClass.measured
    assert not container.direct_measurement and container.evidence_class == EvidenceClass.estimated
    metrics = phases["[RUNTIME]"]["data"]
    metrics["psu_energy_ac_xgboost_machine"] = metrics.pop(MACHINE)
    model, _ = PARSERS[GMT](json.dumps(data), opts)
    assert not model.direct_measurement and model.evidence_class == EvidenceClass.estimated


def test_gmt_filter_is_idempotent_and_does_not_require_container_data():
    data = json.loads(GMT_SAMPLE.read_text())
    options = ImportOptions(host_name="host")
    machine, container = PARSERS[GMT](json.dumps(data), options)
    selected = PARSERS[GMT](json.dumps(data), ImportOptions(host_name="host", metric=CONTAINER))
    assert [o.observation_id for o in selected] == [container.observation_id]
    del data["phase_stats"]["data"]["[RUNTIME]"]["data"][CONTAINER]
    assert [o.observation_id for o in PARSERS[GMT](json.dumps(data), options)] == [machine.observation_id]


@pytest.mark.parametrize("value", [-1, True, "100", None, float("inf"), float("nan")])
def test_gmt_rejects_invalid_energy(value):
    data = json.loads(GMT_SAMPLE.read_text())
    metric = data["phase_stats"]["data"]["[RUNTIME]"]["data"][MACHINE]
    metric["data"]["[MACHINE]"]["data"][data["run"]["id"]]["mean"] = value
    with pytest.raises(AdapterError):
        PARSERS[GMT](json.dumps(data), ImportOptions(host_name="host"))


def test_gmt_rejects_failed_runs_and_ambiguous_windows():
    opts = ImportOptions(host_name="host")
    data = json.loads(GMT_SAMPLE.read_text())
    data["run"]["failed"] = True
    with pytest.raises(AdapterError, match="failed run"):
        PARSERS[GMT](json.dumps(data), opts)
    data["run"]["failed"] = False
    data["run"]["phases"] *= 2
    with pytest.raises(AdapterError, match="exactly one"):
        PARSERS[GMT](json.dumps(data), opts)


def test_gmt_rejects_unavailable_metrics_and_mismatched_details():
    data = json.loads(GMT_SAMPLE.read_text())
    with pytest.raises(AdapterError, match="no supported"):
        PARSERS[GMT](json.dumps(data), ImportOptions(host_name="host", metric="unknown"))
    detail = data["phase_stats"]["data"]["[RUNTIME]"]["data"][CONTAINER]["data"]["api"]
    detail["data"] = {"other": {"mean": 1}}
    with pytest.raises(AdapterError, match="same single run"):
        PARSERS[GMT](json.dumps(data), ImportOptions(host_name="host"))


def test_gmt_rejects_mixed_runs_bad_windows_and_wrong_units():
    opts = ImportOptions(host_name="host")
    data = json.loads(GMT_SAMPLE.read_text())
    with pytest.raises(AdapterError):
        PARSERS[GMT](json.dumps(data), ImportOptions())
    data["phase_stats"]["comparison_identifiers"].append("other")
    with pytest.raises(AdapterError):
        PARSERS[GMT](json.dumps(data), opts)
    data["phase_stats"]["comparison_identifiers"].pop()
    phase = data["run"]["phases"][0]
    phase["end"] = phase["start"]
    with pytest.raises(AdapterError):
        PARSERS[GMT](json.dumps(data), opts)
    phase["end"] += 1
    data["phase_stats"]["data"]["[RUNTIME]"]["data"][MACHINE]["unit"] = "mW"
    with pytest.raises(AdapterError):
        PARSERS[GMT](json.dumps(data), opts)


# ---------------------------------------------------------------------------
# CodeCarbon
# ---------------------------------------------------------------------------


def test_codecarbon_parses_rows_as_estimated_energy_windows():
    observations = codecarbon.parse_codecarbon(CODECARBON_CSV, OPTS)
    assert len(observations) == 2
    first = observations[0]
    assert first.source == "codecarbon"
    assert first.source_version == "3.3.3"
    assert first.measurement_type == MeasurementType.energy
    assert first.value == pytest.approx(0.05)
    assert first.unit == "kWh"
    assert first.normalized_value == pytest.approx(180_000.0)
    assert first.evidence_class == EvidenceClass.estimated
    assert first.direct_measurement is False
    assert first.method.value == "modeled_estimate"
    assert first.period_end.isoformat() == "2026-03-01T12:00:00+00:00"
    assert first.duration_seconds() == pytest.approx(600.0)
    assert first.target.container_id == "ctr-1"
    assert first.target.host_name == "demo-host"
    assert first.target.service_name == "storefront"
    assert first.hardware["tracking_mode"] == "machine"
    assert first.hardware["cpu_model"] == "Test CPU"
    assert first.raw_reference.source_file == "emissions.csv"
    assert first.raw_reference.row == 2
    assert first.raw_reference.extra["run_id"] == "run-1"
    assert any("not a direct measurement" in lim for lim in first.quality.limitations)
    # naive timestamps are treated as UTC
    second = observations[1]
    assert second.period_end.isoformat() == "2026-03-01T12:10:00+00:00"
    # energy_consumed absent -> fallback to cpu + gpu + ram
    assert second.value == pytest.approx(0.03)
    assert any("sum of cpu_energy" in note for note in second.quality.limitations)
    assert second.raw_reference.row == 3
    assert first.observation_id != second.observation_id


def test_codecarbon_requires_identity():
    with pytest.raises(AdapterError, match="identity"):
        codecarbon.parse_codecarbon(CODECARBON_CSV, ImportOptions())


def test_codecarbon_missing_columns_and_empty_file():
    with pytest.raises(AdapterError, match="empty"):
        codecarbon.parse_codecarbon("", OPTS)
    with pytest.raises(AdapterError, match="missing required column"):
        codecarbon.parse_codecarbon("project_name,duration\nx,1\n", OPTS)
    with pytest.raises(AdapterError, match="neither 'energy_consumed'"):
        codecarbon.parse_codecarbon("timestamp,duration\n2026-03-01T12:00:00Z,10\n", OPTS)
    with pytest.raises(AdapterError, match="no data rows"):
        codecarbon.parse_codecarbon("timestamp,duration,energy_consumed\n", OPTS)


def test_codecarbon_rejects_bad_values():
    bad_ts = "timestamp,duration,energy_consumed\nnot-a-date,10,0.1\n"
    with pytest.raises(AdapterError, match="row 2"):
        codecarbon.parse_codecarbon(bad_ts, OPTS)
    neg_duration = "timestamp,duration,energy_consumed\n2026-03-01T12:00:00Z,0,0.1\n"
    with pytest.raises(AdapterError, match="duration must be positive"):
        codecarbon.parse_codecarbon(neg_duration, OPTS)
    neg_energy = "timestamp,duration,energy_consumed\n2026-03-01T12:00:00Z,10,-1\n"
    with pytest.raises(AdapterError, match="must not be negative"):
        codecarbon.parse_codecarbon(neg_energy, OPTS)


def test_codecarbon_live_rows_have_distinct_ids_and_note_limitations():
    csv_text = (
        "timestamp,project_name,run_id,duration,energy_consumed,tracking_mode\n"
        "2026-03-01T12:00:10Z,p,run-live,10,0.001,machine\n"
        "2026-03-01T12:00:20Z,p,run-live,20,0.003,machine\n"
    )
    obs = codecarbon.parse_codecarbon(csv_text, ImportOptions(host_name="h1"))
    assert len(obs) == 2
    assert obs[0].observation_id != obs[1].observation_id
    assert any("running totals" in lim for lim in obs[0].quality.limitations)
    assert obs[0].raw_reference.extra["run_id"] == "run-live"


# ---------------------------------------------------------------------------
# PowerJoular
# ---------------------------------------------------------------------------


def test_powerjoular_system_file_creates_power_windows():
    text = (
        "Timestamp,CPU Usage,Total Power,CPU Power,GPU Power\n"
        "1710000000,12.5,45.2,30.1,5.0\n"
        "1710000001,20.0,48.0,33.0,5.0\n"
        "1710000002,18.0,46.0,31.0,5.0\n"
    )
    obs = powerjoular.parse_powerjoular(text, OPTS)
    assert len(obs) == 2  # final sample dropped
    first = obs[0]
    assert first.measurement_type == MeasurementType.power
    assert first.value == pytest.approx(45.2)
    assert first.unit == "W"
    assert first.normalized_value == pytest.approx(45.2)
    assert first.evidence_class == EvidenceClass.measured
    assert first.method.value == "measured_platform_telemetry"
    assert first.duration_seconds() == pytest.approx(1.0)
    assert first.period_start.timestamp() == pytest.approx(1710000000)
    assert first.period_end.timestamp() == pytest.approx(1710000001)
    assert first.hardware["column"] == "Total Power"
    assert first.raw_reference.extra["cpu_usage"] == pytest.approx(12.5)
    assert any("not a per-request measurement" in lim for lim in first.quality.limitations)
    assert obs[1].value == pytest.approx(48.0)
    assert obs[1].raw_reference.row == 3


def test_powerjoular_process_file_uses_cpu_power_and_iso_timestamps():
    text = (
        "Timestamp,CPU Usage,CPU Power\n"
        "2026-03-01T12:00:00Z,10,12.0\n"
        "2026-03-01T12:00:02Z,40,30.0\n"
        "2026-03-01T12:00:04Z,20,15.0\n"
    )
    obs = powerjoular.parse_powerjoular(text, OPTS)
    assert len(obs) == 2
    assert obs[0].value == pytest.approx(12.0)
    assert obs[0].duration_seconds() == pytest.approx(2.0)
    assert obs[0].hardware["source_file_kind"] == "process"
    assert obs[0].duration_seconds() * obs[0].normalized_value == pytest.approx(24.0)
    assert any("Process file" in lim for lim in obs[0].quality.limitations)


def test_powerjoular_flags_sampling_gaps():
    text = "Timestamp,CPU Usage,Total Power,CPU Power,GPU Power\n0,1,10,8,0\n1,1,10,8,0\n100,1,10,8,0\n101,1,10,8,0\n"
    obs = powerjoular.parse_powerjoular(text, OPTS)
    assert len(obs) == 3
    gap = obs[1]
    assert gap.duration_seconds() == pytest.approx(99.0)
    assert any("sampling gap" in w for w in gap.quality.warnings)
    assert not any("sampling gap" in w for w in obs[0].quality.warnings)


def test_powerjoular_process_file_skips_unreadable_sentinel_intervals():
    # Shape observed from PowerJoular 2.0.0 on Windows when the monitored process exits:
    # both value columns become -1.0000 for every later second.
    text = (
        "Timestamp,CPU Usage,CPU Power\n"
        "1798541093,0.50,9.80\n"
        "1798541094,0.60,10.10\n"
        "1798541095,-1.0000,-1.0000\n"
        "1798541096,-1.0000,-1.0000\n"
        "1798541097,-1.0000,-1.0000\n"
    )
    obs = powerjoular.parse_powerjoular(text, OPTS)
    assert len(obs) == 1
    assert obs[0].value == pytest.approx(9.80)
    assert obs[0].period_start.timestamp() == pytest.approx(1798541093)
    assert obs[0].period_end.timestamp() == pytest.approx(1798541094)
    warnings = obs[0].quality.warnings
    assert any("skipped 3 interval(s)" in w and "-1.0000" in w for w in warnings)


def test_powerjoular_process_file_with_only_sentinels_is_refused():
    text = (
        "Timestamp,CPU Usage,CPU Power\n"
        "1798541093,-1.0000,-1.0000\n"
        "1798541094,-1.0000,-1.0000\n"
        "1798541095,-1.0000,-1.0000\n"
    )
    with pytest.raises(AdapterError, match="no readable intervals"):
        powerjoular.parse_powerjoular(text, OPTS)


def test_powerjoular_process_file_rejects_other_negative_power():
    text = "Timestamp,CPU Usage,CPU Power\n0,0.5,-2.0\n1,0.5,1.0\n"
    with pytest.raises(AdapterError, match="negative"):
        powerjoular.parse_powerjoular(text, OPTS)


def test_powerjoular_errors():
    with pytest.raises(AdapterError, match="identity"):
        powerjoular.parse_powerjoular("Timestamp,Total Power\n0,10\n", ImportOptions())
    with pytest.raises(AdapterError, match="empty"):
        powerjoular.parse_powerjoular("", OPTS)
    with pytest.raises(AdapterError, match="Timestamp"):
        powerjoular.parse_powerjoular("Time,Total Power\n0,10\n", OPTS)
    with pytest.raises(AdapterError, match="Total Power"):
        powerjoular.parse_powerjoular("Timestamp,CPU Usage\n0,10\n", OPTS)
    with pytest.raises(AdapterError, match="at least two samples"):
        powerjoular.parse_powerjoular("Timestamp,Total Power\n0,10\n", OPTS)
    with pytest.raises(AdapterError, match="strictly increasing"):
        powerjoular.parse_powerjoular("Timestamp,Total Power\n0,10\n5,10\n5,11\n", OPTS)
    with pytest.raises(AdapterError, match="negative"):
        powerjoular.parse_powerjoular("Timestamp,Total Power\n0,10\n1,-1\n", OPTS)
    with pytest.raises(AdapterError, match="row 2"):
        powerjoular.parse_powerjoular("Timestamp,Total Power\n0,abc\n1,10\n", OPTS)


# ---------------------------------------------------------------------------
# Kepler
# ---------------------------------------------------------------------------

KEPLER = """# HELP kepler_container_cpu_joules_total Aggregated CPU joules at container level
# TYPE kepler_container_cpu_joules_total counter
kepler_container_cpu_joules_total{container_id="ctr-1",container_name="storefront",node_name="node-a",runtime="containerd",zone="package"} 1000 1767225600000
kepler_container_cpu_joules_total{container_id="ctr-1",container_name="storefront",node_name="node-a",runtime="containerd",zone="core"} 400 1767225600000
kepler_container_cpu_joules_total{container_id="ctr-1",container_name="storefront",node_name="node-a",runtime="containerd",zone="package"} 4600 1767225610000
kepler_container_cpu_joules_total{container_id="ctr-1",container_name="storefront",node_name="node-a",runtime="containerd",zone="core"} 600 1767225610000
kepler_container_cpu_joules_total{container_id="ctr-1",container_name="storefront",node_name="node-a",runtime="containerd",zone="package"} 2200 1767225620000
kepler_container_cpu_joules_total{container_id="ctr-1",container_name="storefront",node_name="node-a",runtime="containerd",zone="package"} 5200 1767225630000
kepler_container_cpu_joules_total{container_id="ctr-2",container_name="billing",node_name="node-a",runtime="containerd",zone="package"} NaN 1767225600000
kepler_node_cpu_joules_total{node_name="node-a",zone="package"} 999999 1767225600000
"""


def test_kepler_converts_cumulative_counter_to_window_deltas():
    obs = kepler.parse_kepler(KEPLER, ImportOptions())
    assert len(obs) == 2  # third delta is a counter reset, NaN skipped, other metrics ignored
    first = obs[0]
    assert first.source == "kepler"
    assert first.measurement_type == MeasurementType.energy
    assert first.value == pytest.approx(3600.0)
    assert first.unit == "J"
    assert first.evidence_class == EvidenceClass.measured
    assert first.method.value == "measured_hardware_counter"
    assert first.duration_seconds() == pytest.approx(10.0)
    assert first.target.container_id == "ctr-1"
    assert first.target.container_name == "storefront"
    assert first.target.host_name == "node-a"
    assert first.hardware["zone"] == "package"
    assert first.hardware["runtime"] == "containerd"
    assert first.raw_reference.extra["counter_start_joules"] == pytest.approx(1000.0)
    assert first.raw_reference.extra["counter_end_joules"] == pytest.approx(4600.0)
    assert obs[1].value == pytest.approx(3000.0)
    assert obs[1].period_start.timestamp() == pytest.approx(1767225620.0)
    assert any("counter reset" in w for w in obs[0].quality.warnings)
    assert all(o.hardware["zone"] == "package" for o in obs)
    assert any("RAPL zones overlap" in lim for lim in first.quality.limitations)


def test_kepler_explicit_options_override_labels_and_zone():
    opts = ImportOptions(
        container_id="ctr-demo-01",
        container_name="storefront-web",
        service_name="storefront",
        host_name="demo-host",
        metric="kepler_container_cpu_joules_total",
        zone="core",
    )
    obs = kepler.parse_kepler(KEPLER, opts)
    assert len(obs) == 1  # only the core-zone series delta 200 J
    first = obs[0]
    assert first.value == pytest.approx(200.0)
    assert first.target.container_id == "ctr-demo-01"
    assert first.target.container_name == "storefront-web"
    assert first.target.service_name == "storefront"
    assert first.target.host_name == "demo-host"
    assert first.hardware["zone"] == "core"


def test_kepler_errors():
    with pytest.raises(AdapterError, match="no samples of metric"):
        kepler.parse_kepler("# nothing\nother_metric 1 1000\n", ImportOptions())
    with pytest.raises(AdapterError, match="no timestamp"):
        kepler.parse_kepler(
            'kepler_container_cpu_joules_total{container_id="c",zone="package"} 10\n'
            'kepler_container_cpu_joules_total{container_id="c",zone="package"} 20\n',
            ImportOptions(),
        )
    with pytest.raises(AdapterError, match="zones present"):
        kepler.parse_kepler(KEPLER, ImportOptions(zone="dram"))
    with pytest.raises(AdapterError, match="no energy deltas"):
        kepler.parse_kepler(
            'kepler_container_cpu_joules_total{container_id="c",zone="package"} 10 1000\n',
            ImportOptions(),
        )


# ---------------------------------------------------------------------------
# Scaphandre (Prometheus metrics with explicit timestamps)
# ---------------------------------------------------------------------------

SCAPHANDRE = """# HELP scaph_host_energy_microjoules Host energy
# TYPE scaph_host_energy_microjoules counter
scaph_host_energy_microjoules{value_source="powercap_rapl_psys"} 12000000000 1772366400000
scaph_host_energy_microjoules{value_source="powercap_rapl_psys"} 12400000000 1772366410000
scaph_host_energy_microjoules{value_source="powercap_rapl_psys"} 12820000000 1772366420000
scaph_host_energy_microjoules{value_source="powercap_rapl_psys"} 13200000000 1772366430000
# TYPE scaph_host_power_microwatts gauge
scaph_host_power_microwatts{value_source="powercap_rapl_psys"} 40000000 1772366400000
scaph_host_power_microwatts{value_source="powercap_rapl_psys"} 42000000 1772366410000
scaph_host_power_microwatts{value_source="powercap_rapl_psys"} 38000000 1772366420000
scaph_host_power_microwatts{value_source="powercap_rapl_psys"} 40000000 1772366430000
# TYPE scaph_process_power_consumption_microwatts gauge
scaph_process_power_consumption_microwatts{cmdline="/usr/local/bin/storefront --api-key=secret",container_id="ctr-1",container_names="/storefront",container_runtime="containerd",container_scheduler="docker",exe="/usr/local/bin/storefront",pid="4242"} 6000000 1772366400000
scaph_process_power_consumption_microwatts{cmdline="/usr/local/bin/storefront --api-key=secret",container_id="ctr-1",container_names="/storefront",container_runtime="containerd",container_scheduler="docker",exe="/usr/local/bin/storefront",pid="4242"} 7500000 1772366410000
scaph_process_power_consumption_microwatts{cmdline="/usr/local/bin/storefront --api-key=secret",container_id="ctr-1",container_names="/storefront",container_runtime="containerd",container_scheduler="docker",exe="/usr/local/bin/storefront",pid="4242"} 5000000 1772366420000
scaph_process_power_consumption_microwatts{cmdline="/usr/local/bin/storefront --api-key=secret",container_id="ctr-1",container_names="/storefront",container_runtime="containerd",container_scheduler="docker",exe="/usr/local/bin/storefront",pid="4242"} 7000000 1772366430000
scaph_process_power_consumption_microwatts{exe="/srv/checkout",kubernetes_node_name="node-a",kubernetes_pod_name="checkout-7c9",kubernetes_pod_namespace="shop",pid="5150"} 3000000 1772366400000
scaph_process_power_consumption_microwatts{exe="/srv/checkout",kubernetes_node_name="node-a",kubernetes_pod_name="checkout-7c9",kubernetes_pod_namespace="shop",pid="5150"} 4000000 1772366410000
scaph_process_power_consumption_microwatts{exe="/srv/checkout",kubernetes_node_name="node-a",kubernetes_pod_name="checkout-7c9",kubernetes_pod_namespace="shop",pid="5150"} 3500000 1772366420000
scaph_process_power_consumption_microwatts{exe="/srv/checkout",kubernetes_node_name="node-a",kubernetes_pod_name="checkout-7c9",kubernetes_pod_namespace="shop",pid="5150"} 3200000 1772366430000
scaph_process_power_consumption_microwatts{container_id="ctr-1",container_names="/storefront",exe="/bin/other",pid="4242"} NaN 1772366400000
"""


def test_scaphandre_host_energy_power_and_process_power():
    options = ImportOptions(host_name="demo-host", source_file="scaphandre.txt")
    obs = scaphandre.parse_scaphandre(SCAPHANDRE, options)
    # 3 host-energy deltas + 3 host-power windows + 3 container process windows + 3 pod windows
    assert len(obs) == 12

    energy = [o for o in obs if o.hardware["metric"] == "scaph_host_energy_microjoules"]
    assert [round(o.value, 6) for o in energy] == [400.0, 420.0, 380.0]
    first = energy[0]
    assert first.source == "scaphandre"
    assert first.adapter == "scaphandre-prometheus"
    assert first.measurement_type == MeasurementType.energy
    assert first.unit == "J"
    assert first.normalized_value == pytest.approx(400.0)
    assert first.evidence_class == EvidenceClass.measured
    assert first.method.value == "measured_hardware_counter"
    assert first.direct_measurement is True
    assert first.target.host_name == "demo-host"
    assert first.duration_seconds() == pytest.approx(10.0)
    assert first.period_start.timestamp() == pytest.approx(1772366400.0)
    assert first.period_end.timestamp() == pytest.approx(1772366410.0)
    assert first.hardware["value_source"] == "powercap_rapl_psys"
    assert first.raw_reference.extra["counter_start_microjoules"] == pytest.approx(12_000_000_000.0)
    assert first.raw_reference.extra["delta_microjoules"] == pytest.approx(400_000_000.0)
    assert first.raw_reference.source_file == "scaphandre.txt"
    assert any("RAPL" in lim for lim in first.quality.limitations)
    assert any("non-finite" in w for w in first.quality.warnings)

    host_power = [o for o in obs if o.hardware["metric"] == "scaph_host_power_microwatts"]
    assert [o.value for o in host_power] == [pytest.approx(40.0), pytest.approx(42.0), pytest.approx(38.0)]
    assert all(o.measurement_type == MeasurementType.power for o in host_power)
    assert all(o.evidence_class == EvidenceClass.measured for o in host_power)
    assert all(o.method.value == "measured_platform_telemetry" for o in host_power)
    assert host_power[0].quality.grade.value == "medium"
    assert host_power[0].normalized_value == pytest.approx(40.0)
    assert host_power[0].raw_reference.extra["raw_value_microwatts"] == pytest.approx(40_000_000.0)

    container = [
        o
        for o in obs
        if o.hardware["metric"] == "scaph_process_power_consumption_microwatts"
        and o.target.container_id == "ctr-1"
    ]
    assert len(container) == 3
    assert [o.value for o in container] == [pytest.approx(6.0), pytest.approx(7.5), pytest.approx(5.0)]
    proc = container[0]
    assert proc.evidence_class == EvidenceClass.estimated
    assert proc.method.value == "modeled_estimate"
    assert proc.direct_measurement is False
    assert proc.quality.grade.value == "low"
    assert proc.target.container_name == "storefront"
    assert proc.target.process_pid == 4242
    assert proc.target.host_name == "demo-host"
    assert proc.hardware["exe"] == "/usr/local/bin/storefront"
    assert proc.hardware["container_scheduler"] == "docker"
    assert proc.hardware["labels"]["cmdline"] == "[redacted]"
    assert "secret" not in json.dumps(proc.model_dump(mode="json"))
    assert proc.raw_reference.extra["labels"]["cmdline"] == "[redacted]"
    assert any("Estimated, not measured per process" in lim for lim in proc.quality.limitations)
    assert any("CPU usage share" in lim for lim in proc.quality.limitations)

    pod = [o for o in obs if o.target.k8s_pod_name == "checkout-7c9"]
    assert len(pod) == 3
    assert [o.value for o in pod] == [pytest.approx(3.0), pytest.approx(4.0), pytest.approx(3.5)]
    assert pod[0].target.k8s_pod_name == "checkout-7c9"
    assert pod[0].target.k8s_namespace == "shop"
    assert pod[0].target.k8s_node_name == "node-a"
    # Explicit host option overrides the Kubernetes node as host_name.
    assert pod[0].target.host_name == "demo-host"
    assert pod[0].target.process_pid == 5150


def test_scaphandre_metric_filter_and_explicit_identity_overrides():
    options = ImportOptions(
        metric=scaphandre.METRIC_PROCESS_POWER,
        container_id="ctr-override",
        container_name="override-name",
        host_name="demo-host",
        service_name="storefront",
        source_file="scaphandre.txt",
    )
    obs = scaphandre.parse_scaphandre(SCAPHANDRE, options)
    assert len(obs) == 6
    assert all(o.hardware["metric"] == scaphandre.METRIC_PROCESS_POWER for o in obs)
    # The container series keeps its labels (container_names) unless explicitly overridden.
    assert {o.target.container_id for o in obs} == {"ctr-override"}
    assert {o.target.container_name for o in obs} == {"override-name"}
    assert {o.target.host_name for o in obs} == {"demo-host"}
    assert {o.target.service_name for o in obs} == {"storefront"}
    assert {o.adapter for o in obs} == {"scaphandre-prometheus"}


def test_scaphandre_accepts_all_and_omitted_metric_filter():
    options = ImportOptions(host_name="demo-host")
    assert len(scaphandre.parse_scaphandre(SCAPHANDRE, options)) == 12
    for raw in ("", "all", "*", "ALL"):
        filtered = ImportOptions(host_name="demo-host", metric=raw)
        assert len(scaphandre.parse_scaphandre(SCAPHANDRE, filtered)) == 12


def test_scaphandre_requires_timestamps_and_rejects_unstamped_scrapes():
    unstamped = "scaph_host_power_microwatts 40000000\nscaph_host_power_microwatts 42000000\n"
    with pytest.raises(AdapterError, match="no timestamp"):
        scaphandre.parse_scaphandre(unstamped, ImportOptions(host_name="demo-host"))


def test_scaphandre_errors_are_specific():
    with pytest.raises(AdapterError, match="unsupported Scaphandre metric"):
        scaphandre.parse_scaphandre(SCAPHANDRE, ImportOptions(host_name="h", metric="scaph_other_watts"))
    with pytest.raises(AdapterError, match="no supported Scaphandre metrics"):
        scaphandre.parse_scaphandre("other_metric 1 1000\n", ImportOptions(host_name="h"))
    # A supported metric that is absent from a snapshot that contains another supported metric:
    with pytest.raises(AdapterError, match="no samples of metric"):
        scaphandre.parse_scaphandre(
            "scaph_host_power_microwatts 40000000 1000\nscaph_host_power_microwatts 41000000 2000\n",
            ImportOptions(host_name="h", metric=scaphandre.METRIC_HOST_ENERGY),
        )
    with pytest.raises(AdapterError, match="negative value"):
        scaphandre.parse_scaphandre(
            "scaph_host_power_microwatts -1 1000\nscaph_host_power_microwatts 1 2000\n",
            ImportOptions(host_name="h"),
        )
    with pytest.raises(AdapterError, match="invalid value"):
        scaphandre.parse_scaphandre(
            "scaph_host_power_microwatts abc 1000\nscaph_host_power_microwatts 1 2000\n",
            ImportOptions(host_name="h"),
        )
    with pytest.raises(AdapterError, match="no host, container or process identity"):
        scaphandre.parse_scaphandre(
            "scaph_host_power_microwatts 40000000 1000\nscaph_host_power_microwatts 41000000 2000\n",
            ImportOptions(),
        )
    with pytest.raises(AdapterError, match="no usable timestamped samples"):
        scaphandre.parse_scaphandre(
            "scaph_host_power_microwatts NaN 1000\nscaph_host_power_microwatts NaN 2000\n",
            ImportOptions(host_name="h"),
        )
    with pytest.raises(AdapterError, match="no Scaphandre observations"):
        scaphandre.parse_scaphandre(
            "scaph_host_power_microwatts 40000000 1000\n", ImportOptions(host_name="h")
        )
    with pytest.raises(AdapterError, match="no Scaphandre observations"):
        # Only zero-delta counter samples -> nothing to import.
        scaphandre.parse_scaphandre(
            "scaph_host_energy_microjoules 1000 1000\nscaph_host_energy_microjoules 1000 2000\n",
            ImportOptions(host_name="h"),
        )


def test_scaphandre_counter_resets_gaps_and_duplicate_timestamps():
    text = (
        "scaph_host_energy_microjoules 1000000 1000\n"
        "scaph_host_energy_microjoules 2000000 2000\n"
        "scaph_host_energy_microjoules 500000 3000\n"
        "scaph_host_energy_microjoules 1500000 4000\n"
        "scaph_host_energy_microjoules 1500000 4000\n"
        "scaph_host_power_microwatts 10000000 1000\n"
        "scaph_host_power_microwatts 10000000 2000\n"
        "scaph_host_power_microwatts 10000000 3000\n"
        "scaph_host_power_microwatts 10000000 2000\n"
    )
    obs = scaphandre.parse_scaphandre(
        text, ImportOptions(host_name="h", metric=scaphandre.METRIC_HOST_ENERGY)
    )
    assert len(obs) == 2
    assert [o.value for o in obs] == [pytest.approx(1.0), pytest.approx(1.0)]
    assert any("counter reset" in w for w in obs[0].quality.warnings)
    assert any("non-increasing" in w for w in obs[0].quality.warnings)

    # A long sampling gap on a gauge window is kept but flagged.
    gauge = (
        "scaph_host_power_microwatts 10000000 0\n"
        "scaph_host_power_microwatts 10000000 1000\n"
        "scaph_host_power_microwatts 10000000 101000\n"
        "scaph_host_power_microwatts 10000000 102000\n"
    )
    powers = scaphandre.parse_scaphandre(
        gauge, ImportOptions(host_name="h", metric=scaphandre.METRIC_HOST_POWER)
    )
    assert len(powers) == 3
    assert any("sampling gap" in w for w in powers[1].quality.warnings)
    assert not any("sampling gap" in w for w in powers[0].quality.warnings)


def test_scaphandre_example_fixture_imports_with_sample_command_shape():
    from pathlib import Path

    fixture = Path(__file__).resolve().parent.parent / "examples" / "scaphandre" / "scaphandre_snapshot.txt"
    text = fixture.read_text(encoding="utf-8")
    obs = scaphandre.parse_scaphandre(text, ImportOptions(host_name="demo-host", source_file=fixture.name))
    assert len(obs) == 12
    assert any(o.evidence_class == EvidenceClass.estimated for o in obs)
    assert any(o.evidence_class == EvidenceClass.measured for o in obs)
    assert "synthetic-secret-value" not in json.dumps([o.model_dump(mode="json") for o in obs])


def _scaphandre_json_reports(hosts, consumers=None):
    reports = []
    for index, microwatts in enumerate(hosts):
        ts = 1772366400.0 + index * 10
        report_consumers = []
        for consumer in consumers or []:
            if index >= len(consumer["consumption"]):
                continue
            report_consumers.append(
                {
                    "exe": consumer["exe"],
                    "cmdline": consumer.get("cmdline", f"{consumer['exe']} --serve"),
                    "pid": consumer["pid"],
                    "resources_usage": None,
                    "consumption": consumer["consumption"][index],
                    "timestamp": ts,
                    "container": consumer.get("container"),
                }
            )
        reports.append(
            {
                "host": {"consumption": microwatts, "timestamp": ts, "components": {"disks": []}},
                "consumers": report_consumers,
                "sockets": [],
            }
        )
    return reports


def test_scaphandre_json_imports_host_and_process_power_with_evidence_split():
    fixture = Path(__file__).resolve().parent.parent / "examples" / "scaphandre" / "scaphandre_export.json"
    text = fixture.read_text(encoding="utf-8")
    options = ImportOptions(host_name="demo-host", source_file=fixture.name)
    obs = scaphandre.parse_scaphandre_json(text, options)
    # 3 host windows + 3 storefront container windows + 3 checkout process windows.
    assert len(obs) == 9
    assert {o.adapter for o in obs} == {"scaphandre-json"}
    assert all(o.measurement_type == MeasurementType.power for o in obs)
    assert all(o.unit == "W" for o in obs)
    assert all(o.source == "scaphandre" for o in obs)
    assert all(o.duration_seconds() == pytest.approx(10.0) for o in obs)

    host = [o for o in obs if o.hardware["metric"] == scaphandre.METRIC_HOST_POWER]
    assert [o.value for o in host] == [
        pytest.approx(40.0),
        pytest.approx(42.0),
        pytest.approx(38.0),
    ]
    assert all(o.evidence_class == EvidenceClass.measured for o in host)
    assert all(o.method.value == "measured_platform_telemetry" for o in host)
    assert all(o.direct_measurement is True for o in host)
    assert all(o.quality.grade.value == "medium" for o in host)
    assert all(o.target.host_name == "demo-host" for o in host)
    assert host[0].raw_reference.source_file == fixture.name
    assert host[0].raw_reference.row == 1
    assert host[0].raw_reference.extra["format"] == "scaphandre-json"
    assert host[0].raw_reference.extra["raw_value_microwatts"] == pytest.approx(40_000_000.0)
    assert host[0].hardware["format"] == "json"
    assert any("platform telemetry" in lim for lim in host[0].quality.limitations)

    container = [o for o in obs if o.target.container_id == "ctr-1"]
    assert len(container) == 3
    assert [o.value for o in container] == [
        pytest.approx(6.0),
        pytest.approx(7.5),
        pytest.approx(5.0),
    ]
    proc = container[0]
    assert proc.evidence_class == EvidenceClass.estimated
    assert proc.method.value == "modeled_estimate"
    assert proc.direct_measurement is False
    assert proc.quality.grade.value == "low"
    assert proc.target.container_name == "storefront"
    assert proc.target.process_pid == 4242
    assert proc.target.host_name == "demo-host"
    assert proc.hardware["exe"] == "/usr/local/bin/storefront"
    assert proc.hardware["container_runtime"] == "containerd"
    assert proc.hardware["container_scheduler"] == "docker"
    assert proc.hardware["cmdline"] == "[redacted]"
    assert proc.hardware["labels"]["cmdline"] == "[redacted]"
    assert any("Estimated, not measured per process" in lim for lim in proc.quality.limitations)
    assert any("top consumers" in lim for lim in proc.quality.limitations)
    assert "synthetic-secret-value" not in json.dumps([o.model_dump(mode="json") for o in obs])

    plain = [o for o in obs if o.target.process_pid == 5150]
    assert len(plain) == 3
    assert [o.value for o in plain] == [
        pytest.approx(3.0),
        pytest.approx(4.0),
        pytest.approx(3.5),
    ]
    assert plain[0].target.container_id is None
    assert plain[0].target.host_name == "demo-host"
    assert plain[0].hardware["exe"] == "/srv/checkout"


def test_scaphandre_json_metric_filter_and_identity_overrides():
    options = ImportOptions(
        metric=scaphandre.METRIC_PROCESS_POWER,
        host_name="demo-host",
        container_id="ctr-override",
        container_name="override-name",
        service_name="storefront",
    )
    payload = _scaphandre_json_reports(
        [40_000_000.0, 41_000_000.0],
        [
            {
                "exe": "/srv/app",
                "pid": 42,
                "consumption": [6_000_000.0, 7_000_000.0],
                "container": {"id": "ctr-1", "name": "/app", "runtime": "runc", "scheduler": "docker"},
            }
        ],
    )
    text = json.dumps(payload)
    process_only = scaphandre.parse_scaphandre_json(text, options)
    assert len(process_only) == 1
    assert process_only[0].hardware["metric"] == scaphandre.METRIC_PROCESS_POWER
    assert process_only[0].target.container_id == "ctr-override"
    assert process_only[0].target.container_name == "override-name"
    assert process_only[0].target.service_name == "storefront"
    assert process_only[0].target.host_name == "demo-host"

    host_only = scaphandre.parse_scaphandre_json(
        text, ImportOptions(host_name="h", metric=scaphandre.METRIC_HOST_POWER)
    )
    assert len(host_only) == 1
    assert host_only[0].hardware["metric"] == scaphandre.METRIC_HOST_POWER
    assert host_only[0].value == pytest.approx(40.0)

    for value in ("", "all", "*", "ALL"):
        assert len(scaphandre.parse_scaphandre_json(text, ImportOptions(host_name="h", metric=value))) == 2

    with pytest.raises(AdapterError, match="unsupported Scaphandre JSON metric"):
        scaphandre.parse_scaphandre_json(
            text, ImportOptions(host_name="h", metric=scaphandre.METRIC_HOST_ENERGY)
        )


def test_scaphandre_json_rejects_bad_or_missing_metric_and_bad_shapes():
    with pytest.raises(AdapterError, match="not valid JSON"):
        scaphandre.parse_scaphandre_json('[{"host":', ImportOptions(host_name="h"))
    with pytest.raises(AdapterError, match="must be a JSON array"):
        scaphandre.parse_scaphandre_json('{"host": {}}', ImportOptions(host_name="h"))
    with pytest.raises(AdapterError, match="contains no reports"):
        scaphandre.parse_scaphandre_json("[]", ImportOptions(host_name="h"))
    with pytest.raises(AdapterError, match="each entry must be an object"):
        scaphandre.parse_scaphandre_json("[1]", ImportOptions(host_name="h"))
    with pytest.raises(AdapterError, match="host must be an object"):
        scaphandre.parse_scaphandre_json('[{"consumers": []}]', ImportOptions(host_name="h"))
    with pytest.raises(AdapterError, match="consumers must be a list"):
        scaphandre.parse_scaphandre_json(
            json.dumps([{"host": {"consumption": 1.0, "timestamp": 1.0}, "consumers": "x"}]),
            ImportOptions(host_name="h"),
        )
    with pytest.raises(AdapterError, match="must be an object"):
        scaphandre.parse_scaphandre_json(
            json.dumps([{"host": {"consumption": 1.0, "timestamp": 1.0}, "consumers": [1]}]),
            ImportOptions(host_name="h"),
        )
    with pytest.raises(AdapterError, match="consumption must be a number"):
        scaphandre.parse_scaphandre_json(
            json.dumps([{"host": {"consumption": "x", "timestamp": 1.0}}]),
            ImportOptions(host_name="h"),
        )
    with pytest.raises(AdapterError, match="negative value"):
        scaphandre.parse_scaphandre_json(
            json.dumps(
                [
                    {"host": {"consumption": -1.0, "timestamp": 1.0}},
                    {"host": {"consumption": 1.0, "timestamp": 2.0}},
                ]
            ),
            ImportOptions(host_name="h"),
        )
    with pytest.raises(AdapterError, match="pid must be an integer"):
        scaphandre.parse_scaphandre_json(
            json.dumps(
                [
                    {
                        "host": {"consumption": 1.0, "timestamp": 1.0},
                        "consumers": [{"exe": "/a", "pid": "42", "consumption": 1.0, "timestamp": 1.0}],
                    }
                ]
            ),
            ImportOptions(host_name="h"),
        )
    with pytest.raises(AdapterError, match="exe must be a non-empty string"):
        scaphandre.parse_scaphandre_json(
            json.dumps(
                [
                    {
                        "host": {"consumption": 1.0, "timestamp": 1.0},
                        "consumers": [{"exe": "", "pid": 42, "consumption": 1.0, "timestamp": 1.0}],
                    }
                ]
            ),
            ImportOptions(host_name="h"),
        )
    with pytest.raises(AdapterError, match="container must be an object or null"):
        scaphandre.parse_scaphandre_json(
            json.dumps(
                [
                    {
                        "host": {"consumption": 1.0, "timestamp": 1.0},
                        "consumers": [
                            {
                                "exe": "/a",
                                "pid": 42,
                                "consumption": 1.0,
                                "timestamp": 1.0,
                                "container": "ctr",
                            }
                        ],
                    }
                ]
            ),
            ImportOptions(host_name="h"),
        )
    with pytest.raises(AdapterError, match="unsupported Scaphandre JSON metric"):
        scaphandre.parse_scaphandre_json("[]", ImportOptions(host_name="h", metric="scaph_other"))


def test_scaphandre_json_missing_filtered_metric_and_identity_errors():
    only_host = json.dumps(
        [
            {"host": {"consumption": 1_000_000.0, "timestamp": 1.0}},
            {"host": {"consumption": 2_000_000.0, "timestamp": 2.0}},
        ]
    )
    with pytest.raises(AdapterError, match="no samples of metric"):
        scaphandre.parse_scaphandre_json(
            only_host, ImportOptions(host_name="h", metric=scaphandre.METRIC_PROCESS_POWER)
        )
    with pytest.raises(AdapterError, match="carries no host name"):
        scaphandre.parse_scaphandre_json(only_host, ImportOptions())
    with pytest.raises(AdapterError, match="had no timestamp"):
        scaphandre.parse_scaphandre_json('[{"host": {"consumption": 1.0}}]', ImportOptions(host_name="h"))
    with pytest.raises(AdapterError, match="null/non-finite samples"):
        scaphandre.parse_scaphandre_json(
            '[{"host": {"consumption": null, "timestamp": 1.0}}]', ImportOptions(host_name="h")
        )


def test_scaphandre_json_skips_short_series_duplicates_and_flags_gaps():
    # Host reports at 0, 1, 1, 101, 102 seconds: the duplicate pair is skipped and 1->101 is a gap.
    payload = [
        {"host": {"consumption": 10_000_000.0, "timestamp": ts}} for ts in (0.0, 1.0, 1.0, 101.0, 102.0)
    ]
    # A consumer that appears in only one report cannot form a window.
    payload[0]["consumers"] = [
        {
            "exe": "/srv/once",
            "pid": 7,
            "consumption": 1_000_000.0,
            "timestamp": 0.0,
            "cmdline": "/srv/once --token=synthetic-once-secret",
        }
    ]
    obs = scaphandre.parse_scaphandre_json(json.dumps(payload), ImportOptions(host_name="h"))
    host = [o for o in obs if o.hardware["metric"] == scaphandre.METRIC_HOST_POWER]
    assert len(host) == 3
    assert [o.value for o in host] == [pytest.approx(10.0)] * 3
    assert any("sampling gap" in w for w in host[1].quality.warnings)
    assert not any("sampling gap" in w for w in host[0].quality.warnings)
    assert any("fewer than two timestamped reports were skipped" in w for w in host[0].quality.warnings)
    assert any("non-increasing timestamps were skipped" in w for w in host[0].quality.warnings)
    assert "synthetic-once-secret" not in json.dumps([o.model_dump(mode="json") for o in host])


def test_scaphandre_json_null_samples_are_skipped_and_short_input_errors():
    payload = [
        {"host": {"consumption": 10_000_000.0, "timestamp": 0.0}},
        {"host": {"consumption": None, "timestamp": 1.0}},
        {"host": {"consumption": 10_000_000.0, "timestamp": 2.0}},
    ]
    obs = scaphandre.parse_scaphandre_json(json.dumps(payload), ImportOptions(host_name="h"))
    assert len(obs) == 1
    assert obs[0].duration_seconds() == pytest.approx(2.0)
    assert any("null/non-finite sample" in w for w in obs[0].quality.warnings)

    with pytest.raises(AdapterError, match="no Scaphandre observations"):
        scaphandre.parse_scaphandre_json(
            json.dumps([{"host": {"consumption": 10_000_000.0, "timestamp": 0.0}}]),
            ImportOptions(host_name="h"),
        )


# ---------------------------------------------------------------------------
# generic JSON
# ---------------------------------------------------------------------------


def test_generic_json_keeps_declarations_and_derives_classes():
    payload = [
        {
            "source": "my-exporter",
            "measurement_type": "energy",
            "value": 1.5,
            "unit": "kJ",
            "period_start": "2026-03-01T12:00:00Z",
            "period_end": "2026-03-01T12:01:00Z",
            "target": {"container_id": "ctr-9"},
            "direct_measurement": True,
            "method": "measured_hardware_counter",
        },
        {
            "source": "my-exporter",
            "measurement_type": "power",
            "value": 12.0,
            "unit": "W",
            "period_start": "2026-03-01T12:00:00Z",
            "period_end": "2026-03-01T12:01:00Z",
            "target": {"container_id": "ctr-9"},
            "direct_measurement": False,
            "method": "modeled_estimate",
            "quality": {"grade": "low", "warnings": ["fallback model"], "limitations": ["no RAPL"]},
        },
        {
            "source": "demo",
            "measurement_type": "carbon_emissions",
            "value": 50,
            "unit": "gCO2e",
            "period_start": "2026-03-01T12:00:00Z",
            "period_end": "2026-03-01T12:01:00Z",
            "method": "synthetic_fixture",
        },
    ]
    obs = generic_json.parse_generic_json(json.dumps({"observations": payload}), OPTS)
    assert [o.evidence_class for o in obs] == [
        EvidenceClass.measured,
        EvidenceClass.estimated,
        EvidenceClass.synthetic,
    ]
    assert obs[0].normalized_value == pytest.approx(1500.0)
    assert obs[1].quality.grade.value == "low"
    assert obs[1].quality.warnings == ["fallback model"]
    assert obs[2].measurement_type == MeasurementType.carbon_emissions
    assert obs[0].raw_reference.row == 2
    assert obs[1].raw_reference.row == 3


def test_generic_json_validation_errors():
    base = {
        "measurement_type": "energy",
        "value": 1,
        "unit": "J",
        "period_start": "2026-03-01T12:00:00Z",
        "period_end": "2026-03-01T12:01:00Z",
        "method": "measured_hardware_counter",
        "target": {"host_name": "h1"},
    }
    with pytest.raises(AdapterError, match="invalid JSON"):
        generic_json.parse_generic_json("{nope", OPTS)
    with pytest.raises(AdapterError, match="non-empty JSON array"):
        generic_json.parse_generic_json("[]", OPTS)
    with pytest.raises(AdapterError, match="method must be one of"):
        generic_json.parse_generic_json(json.dumps([{**base, "method": "vibes"}]), OPTS)
    with pytest.raises(AdapterError, match="item 0"):
        generic_json.parse_generic_json(json.dumps([{**base, "unit": "furlong"}]), OPTS)
    with pytest.raises(AdapterError, match="invalid period_end"):
        generic_json.parse_generic_json(json.dumps([{**base, "period_end": "soon"}]), OPTS)


# ---------------------------------------------------------------------------
# source UTC offset for timezone-less timestamps
# ---------------------------------------------------------------------------


def test_utc_offset_validation():
    with pytest.raises(AdapterError, match="invalid utc_offset"):
        ImportOptions(utc_offset="IST")
    with pytest.raises(AdapterError, match="invalid utc_offset"):
        ImportOptions(utc_offset="+5:30")
    with pytest.raises(AdapterError, match="outside the valid range"):
        ImportOptions(utc_offset="+15:00")
    with pytest.raises(AdapterError, match="outside the valid range"):
        ImportOptions(utc_offset="+14:30")
    assert ImportOptions(utc_offset="Z").source_tz().utcoffset(None) == timedelta(0)
    assert ImportOptions(utc_offset="-0700").source_tz().utcoffset(None) == timedelta(hours=-7)
    assert ImportOptions(utc_offset="+05:30").source_tz().utcoffset(None) == timedelta(hours=5, minutes=30)
    assert ImportOptions().source_tz().utcoffset(None) == timedelta(0)


def test_utc_offset_aligns_naive_codecarbon_rows():
    # Same shape as a real CodeCarbon 3.3.3 row written on an IST (UTC+05:30) host:
    # CodeCarbon writes local wall-clock time without an offset.
    csv_text = (
        "timestamp,project_name,run_id,duration,energy_consumed,tracking_mode,codecarbon_version\n"
        "2026-12-29T16:12:02,p,run-real,3.4366338,1.0375678055822125e-05,process,3.3.3\n"
    )
    as_utc = codecarbon.parse_codecarbon(csv_text, OPTS)
    assert as_utc[0].period_end.isoformat() == "2026-12-29T16:12:02+00:00"
    shifted = codecarbon.parse_codecarbon(csv_text, ImportOptions(host_name="h", utc_offset="+05:30"))
    assert shifted[0].period_end.isoformat() == "2026-12-29T10:42:02+00:00"
    assert shifted[0].duration_seconds() == pytest.approx(3.4366338)
    assert shifted[0].value == pytest.approx(1.0375678055822125e-05)
    assert any("utc-offset" in lim for lim in shifted[0].quality.limitations)
    # A timestamp that already carries an offset is never rewritten by utc_offset.
    explicit = "timestamp,duration,energy_consumed\n2026-12-29T16:12:02+05:30,10,0.001\n"
    obs = codecarbon.parse_codecarbon(explicit, ImportOptions(host_name="h", utc_offset="-08:00"))
    assert obs[0].period_end.isoformat() == "2026-12-29T10:42:02+00:00"


def test_utc_offset_applies_to_naive_powerjoular_iso_timestamps_only():
    text = (
        "Timestamp,CPU Usage,Total Power,CPU Power,GPU Power\n"
        "2026-12-29T16:00:00,12.5,45.2,30.1,5.0\n"
        "2026-12-29T16:00:01,20.0,48.0,33.0,5.0\n"
    )
    shifted = powerjoular.parse_powerjoular(text, ImportOptions(host_name="h", utc_offset="+05:30"))
    assert shifted[0].period_start.isoformat() == "2026-12-29T10:30:00+00:00"
    assert shifted[0].period_end.isoformat() == "2026-12-29T10:30:01+00:00"
    # Numeric epoch seconds, which PowerJoular 2.0.0 actually writes, are timezone-independent.
    numeric = (
        "Timestamp,CPU Usage,Total Power,CPU Power,GPU Power\n"
        "1798540999,0.6077,13.1952,13.1952,0.0000\n"
        "1798541000,0.7637,13.7209,13.7209,0.0000\n"
    )
    plain = powerjoular.parse_powerjoular(numeric, OPTS)
    offset = powerjoular.parse_powerjoular(numeric, ImportOptions(host_name="h", utc_offset="+05:30"))
    assert plain[0].period_start == offset[0].period_start
    assert plain[0].period_start.timestamp() == pytest.approx(1798540999)


def test_utc_offset_applies_to_naive_generic_json_timestamps():
    payload = [
        {
            "source": "demo",
            "measurement_type": "energy",
            "value": 100,
            "unit": "J",
            "period_start": "2026-12-29T16:00:00",
            "period_end": "2026-12-29T16:01:00",
            "method": "measured_hardware_counter",
            "target": {"host_name": "h1"},
        }
    ]
    obs = generic_json.parse_generic_json(json.dumps(payload), ImportOptions(utc_offset="+05:30"))
    assert obs[0].period_start.isoformat() == "2026-12-29T10:30:00+00:00"
    assert obs[0].period_end.isoformat() == "2026-12-29T10:31:00+00:00"


# ---------------------------------------------------------------------------
# synthetic fixture
# ---------------------------------------------------------------------------


def test_synthetic_generator_is_deterministic_and_clearly_labelled(t0):
    first = synthetic.generate_demo_observations(t0, windows=4, window_minutes=5, seed=7)
    second = synthetic.generate_demo_observations(t0, windows=4, window_minutes=5, seed=7)
    other = synthetic.generate_demo_observations(t0, windows=4, window_minutes=5, seed=8)
    assert [o.observation_id for o in first] == [o.observation_id for o in second]
    assert [o.value for o in first] == [o.value for o in second]
    assert [o.value for o in first] != [o.value for o in other]
    assert len(first) == 4
    for o in first:
        assert o.source == "synthetic.fixture"
        assert o.evidence_class == EvidenceClass.synthetic
        assert o.method.value == "synthetic_fixture"
        assert o.duration_seconds() == pytest.approx(300.0)
        assert any("SYNTHETIC FIXTURE" in w for w in o.quality.warnings)
        assert o.hardware["synthetic"] is True
        assert o.target.container_id == "ctr-storefront-01"
        assert 30 * 300 < o.value < 45 * 300
