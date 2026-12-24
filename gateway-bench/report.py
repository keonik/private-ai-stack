import json
import statistics
from pathlib import Path

HERE = Path(__file__).resolve().parent
NAMES = {"litellm": "LiteLLM 1.112.9", "gomodel": "GoModel 0.2.14", "rust": "Rust", "blood": "Blood"}


def spread(values, digits=1):
    return f"{statistics.median(values):.{digits}f} ({min(values):.{digits}f} to {max(values):.{digits}f})"


def table(header, rows):
    print("| " + " | ".join(header) + " |")
    print("|" + "---|" * len(header))
    for row in rows:
        print("| " + " | ".join(row) + " |")
    print()


def main():
    data = json.loads((HERE / "results/bench.json").read_text())
    latency, throughput = data["latency"], data["throughput"]

    def pick(rows, **want):
        return [r for r in rows if all(r[k] == v for k, v in want.items())]

    failed = sum(r["failed"] for r in latency + throughput)
    print(f"Run {data['started']} to {data['finished']}, {len({r['rep'] for r in latency})} repetitions, 5-minute load {data['load5_start']:.1f} at the start and {data['load5_end']:.1f} at the end. Failed requests: {failed}.\n")

    print("### Memory\n")
    table(["", *NAMES.values()], [
        ["Idle RSS, MiB", *[f"{data['idle'][n]['rss_mib']:.1f}" for n in NAMES]],
        ["Highest RSS under load, MiB", *[f"{max(r['rss_mib'] for r in pick(latency, target=n) + pick(throughput, target=n)):.1f}" for n in NAMES]],
        ["Idle, MiB", *[f"{data['idle'][n]['mib']:.1f}" for n in NAMES]],
        ["Idle, anonymous MiB", *[f"{data['idle'][n]['anon_mib']:.1f}" for n in NAMES]],
        ["Highest under load, MiB", *[f"{max(r['mib'] for r in pick(latency, target=n) + pick(throughput, target=n)):.1f}" for n in NAMES]],
        ["Idle CPU, ms per second", *[f"{data['idle'][n]['cpu_ms_per_s']:.2f}" for n in NAMES]],
        ["Start to healthy, s", *[f"{data['idle'][n]['ready_s']:.1f}" for n in NAMES]],
    ])

    for column, title in [("total_p50", "Added latency, p50 ms"), ("total_p99", "Added latency, p99 ms")]:
        print(f"### {title}\n")
        rows = []
        for scenario in ["chat", "embed", "image", "stream", "stream first byte"]:
            key = column.replace("total", "first") if scenario == "stream first byte" else column
            name = "stream" if scenario.startswith("stream") else scenario
            direct = {r["rep"]: r[key] for r in pick(latency, target="direct", scenario=name)}
            rows.append([scenario, *[spread([r[key] - direct[r["rep"]] for r in pick(latency, target=n, scenario=name)], 2) for n in NAMES],
                         f"{statistics.median(direct.values()):.1f}"])
        table(["Scenario", *NAMES.values(), "Mock alone, ms"], rows)

    for column, title, digits in [("rps", "Throughput on one core, requests per second", 0), ("cpu_us_per_request", "Gateway CPU per request, µs", 0),
                                  ("postgres_cpu_us_per_request", "Postgres CPU per request, µs", 0), ("total_p99", "p99 at saturation, ms", 1)]:
        print(f"### {title}\n")
        rows = []
        for scenario in ["chat", "stream", "image"]:
            cells = [spread([r[column] for r in pick(throughput, target=n, scenario=scenario)], digits) for n in NAMES]
            direct = pick(throughput, target="direct", scenario=scenario)
            if column in ("rps", "total_p99"):
                cells.append(spread([r[column] for r in direct], digits))
            else:
                cells.append("")
            rows.append([scenario, *cells])
        table(["Scenario", *NAMES.values(), "Mock alone"], rows)

    print("### Cores used at saturation\n")
    table(["Scenario", *NAMES.values()], [[s, *[spread([r["cores_used"] for r in pick(throughput, target=n, scenario=s)], 2) for n in NAMES]] for s in ["chat", "stream", "image"]])


if __name__ == "__main__":
    main()
