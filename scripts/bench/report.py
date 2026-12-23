"""Turn the session records into `summary.json` (median and range) and the old-vs-new chart.

uv run python scripts/bench/report.py docs/benchmark-data/2026-12-23 docs/performance-chart.svg
"""

from __future__ import annotations

import json
import statistics
import sys
from pathlib import Path
from typing import Any

METRICS = {
    "seconds": lambda r: r["seconds"],
    "tool_calls": lambda r: r["tool_calls"],
    "input_tokens_cached": lambda r: r["tokens"]["input_cache_read"],
    "input_tokens_uncached": lambda r: (
        r["tokens"]["input_uncached"] + r["tokens"]["input_cache_write"]
    ),
    "output_tokens": lambda r: r["tokens"]["output"],
    "cost_usd_api_equivalent": lambda r: round(r["cost_usd_api_equivalent"], 4),
}
CHART = [
    ("seconds", "Time (seconds)", "{:.1f}"),
    ("tool_calls", "Tool calls", "{:.0f}"),
    ("input_tokens_uncached", "Input tokens, not cached", "{:,.0f}"),
    ("output_tokens", "Output tokens", "{:,.0f}"),
    ("cost_usd_api_equivalent", "API-equivalent cost (USD)", "${:.3f}"),
]
STYLE = """
.bg{fill:#ffffff}.t{fill:#191919}.s{fill:#666666}.old{fill:#f47230}.new{fill:#257de0}
.r{stroke:#666666;stroke-width:1.5}
@media (prefers-color-scheme:dark){
.bg{fill:#191919}.t{fill:#efefef}.s{fill:#9c9c9c}.old{fill:#e76624}.new{fill:#338ced}
.r{stroke:#9c9c9c}}
text{font-family:system-ui,-apple-system,"Segoe UI",Helvetica,Arial,sans-serif}
"""


def summarize(runs: list[dict[str, Any]]) -> dict[str, Any]:
    groups: dict[str, list[dict[str, Any]]] = {}
    for run in runs:
        groups.setdefault(run["id"].rsplit("-", 1)[0], []).append(run)
    out: dict[str, Any] = {}
    for name, group in groups.items():
        out[name] = {"runs": len(group), "successes": sum(r["success"] for r in group)}
        for metric, read in METRICS.items():
            values = [read(r) for r in group]
            out[name][metric] = {
                "median": statistics.median(values),
                "min": min(values),
                "max": max(values),
            }
    return out


def chart(summary: dict[str, Any]) -> str:
    left, width, group_h = 230, 330, 62
    height = 84 + group_h * len(CHART) + 34
    rows = []
    for i, (metric, title, fmt) in enumerate(CHART):
        top = 84 + i * group_h
        old, new = summary["old-summary"][metric], summary["new-summary"][metric]
        scale = width / max(old["max"], new["max"])
        rows.append(f'<text class="t" x="24" y="{top + 24}" font-size="14">{title}</text>')
        for j, (cls, data) in enumerate((("old", old), ("new", new))):
            y = top + j * 20
            w, lo, hi = (round(data[k] * scale, 1) for k in ("median", "min", "max"))
            rows.append(
                f'<path class="{cls}" d="M{left} {y}h{w - 4:.1f}a4 4 0 0 1 4 4v10a4 4 0 0 1-4 4'
                f'h-{w - 4:.1f}z"/>'
            )
            if hi > lo:
                rows.append(
                    f'<path class="r" fill="none" d="M{left + lo} {y + 9}H{left + hi}'
                    f'M{left + lo} {y + 5}v8M{left + hi} {y + 5}v8"/>'
                )
            rows.append(
                f'<text class="t" x="{left + max(w, hi) + 10:.1f}" y="{y + 14}" font-size="13">'
                f"{fmt.format(data['median'])}</text>"
            )
    body = "\n".join(rows)
    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 680 {height}" role="img" \
aria-label="Old and new video summary compared; the numbers are in the report table">
<style>{STYLE}</style>
<rect class="bg" width="680" height="{height}" rx="8"/>
<text class="t" x="24" y="32" font-size="17" font-weight="600">One video summary: \
old version and new version</text>
<rect class="old" x="24" y="48" width="12" height="12" rx="3"/>
<text class="s" x="42" y="59" font-size="13">0.1.2, /yt-ozet</text>
<rect class="new" x="150" y="48" width="12" height="12" rx="3"/>
<text class="s" x="168" y="59" font-size="13">0.2.0, /yt-summary</text>
{body}
<text class="s" x="24" y="{height - 16}" font-size="12">Bars: median of 3 runs. Thin lines: \
lowest to highest run. Shorter is better. Each row has its own scale.</text>
</svg>
"""


def main() -> None:
    folder, svg = Path(sys.argv[1]), Path(sys.argv[2])
    summary = summarize(json.loads((folder / "sessions.json").read_text())["runs"])
    (folder / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    svg.write_text(chart(summary))
    print(json.dumps(summary, indent=1))


if __name__ == "__main__":
    main()
