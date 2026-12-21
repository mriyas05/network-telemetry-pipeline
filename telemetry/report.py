"""Create a self-contained, accessible HTML summary from SQLite analytics."""
from html import escape
from pathlib import Path

from .ingest import connect

def fmt(value, unit=""):
    return "—" if value is None else f"{value:,.2f}{unit}"

def build_report(database: Path, output: Path) -> dict:
    if not database.is_file():
        raise FileNotFoundError(database)
    con = connect(database)
    try:
        with con:
            con.execute("BEGIN")
            overall = dict(con.execute("""SELECT COUNT(*) AS samples, COUNT(DISTINCT site) AS sites,
                SUM(CASE WHEN status='down' THEN 1 ELSE 0 END) AS down,
                ROUND(100.0*AVG(CASE WHEN status='up' THEN 1.0 ELSE 0.0 END),2) AS availability,
                ROUND(AVG(latency_ms),2) AS latency
                FROM probes""").fetchone())
            quality = dict(con.execute("""SELECT COUNT(*) AS runs, COALESCE(SUM(total_rows),0) AS total,
                COALESCE(SUM(inserted_rows),0) AS inserted, COALESCE(SUM(duplicate_rows),0) AS duplicates,
                COALESCE(SUM(rejected_rows),0) AS rejected FROM ingestion_runs""").fetchone())
            sites = [dict(r) for r in con.execute("SELECT * FROM site_metrics ORDER BY availability_pct, site")]
            days = [dict(r) for r in con.execute("SELECT * FROM daily_metrics ORDER BY day")]
            reasons = [dict(r) for r in con.execute("SELECT reason,COUNT(*) AS count FROM rejected_rows GROUP BY reason ORDER BY count DESC,reason")]
    finally:
        con.close()
    site_rows = "".join(
        f"<tr><th scope='row'>{escape(r['site'].title())}</th><td>{r['devices']}</td>"
        f"<td>{r['samples']:,}</td><td>{r['down_samples']:,}</td>"
        f"<td>{fmt(r['availability_pct'],'%')}</td><td>{fmt(r['avg_latency_ms'],' ms')}</td>"
        f"<td>{fmt(r['avg_loss_pct'],'%')}</td></tr>" for r in sites
    )
    daily_rows = "".join(
        f"<tr><th scope='row'>{escape(r['day'])}</th><td>{r['samples']:,}</td>"
        f"<td>{r['down_samples']}</td><td><div class='bar'><span style='width:{r['availability_pct']}%'></span>"
        f"</div>{fmt(r['availability_pct'],'%')}</td><td>{fmt(r['avg_latency_ms'],' ms')}</td></tr>"
        for r in days
    )
    reason_rows = "".join(
        f"<tr><th scope='row'>{escape(r['reason'])}</th><td>{r['count']}</td></tr>" for r in reasons
    )
    cards = [
        ("Validated samples", f"{overall['samples']:,}"), ("Monitored sites", str(overall["sites"])),
        ("Sample availability", fmt(overall["availability"], "%")), ("Avg. successful latency", fmt(overall["latency"], " ms"))
    ]
    kpis = "".join(f"<div class='kpi'><span>{label}</span><strong>{value}</strong></div>" for label, value in cards)
    html = f"""<!doctype html>
<html lang='en'><head><meta charset='utf-8'><meta name='viewport' content='width=device-width, initial-scale=1'>
<title>Network telemetry | Batch analytics</title>
<style>
:root {{color-scheme:light;--ink:#143046;--muted:#567080;--border:#d9e6ec;--teal:#0b8078}}
*{{box-sizing:border-box}} body{{margin:0;background:#f3f7f9;color:var(--ink);font:15px/1.55 system-ui,sans-serif}}
main{{max-width:1140px;margin:auto;padding:32px 22px}} header{{padding:24px 0 20px;border-bottom:1px solid var(--border)}}
h1{{font-size:clamp(27px,4vw,43px);margin:8px 0;letter-spacing:-.04em}} h2{{font-size:21px;margin:0 0 12px}}
p{{color:var(--muted)}} .tag{{font-size:12px;color:var(--teal);font-weight:650;text-transform:uppercase;letter-spacing:.09em}}
.kpis{{display:grid;grid-template-columns:repeat(4,1fr);gap:14px;margin:24px 0}}
.kpi,section{{background:#fff;border:1px solid var(--border);border-radius:12px;padding:20px}}
.kpi span{{display:block;font-size:13px;color:var(--muted)}} .kpi strong{{display:block;font-size:28px;letter-spacing:-.04em}}
section{{margin:16px 0;overflow:auto}} table{{border-collapse:collapse;width:100%;min-width:510px}}
th,td{{padding:10px;text-align:right;border-bottom:1px solid var(--border);font-variant-numeric:tabular-nums}}
th:first-child,td:first-child{{text-align:left}} thead th{{font-size:12px;color:var(--muted)}} tbody th{{font-weight:500}}
.bar{{display:inline-block;width:80px;background:#e9eff1;height:8px;border-radius:6px;margin-right:9px;vertical-align:middle;overflow:hidden}}
.bar span{{height:100%;display:block;background:var(--teal)}} .quality{{display:flex;flex-wrap:wrap;gap:24px}}
.quality div{{display:flex;flex-direction:column}} .quality strong{{font-size:22px}} footer{{color:var(--muted);font-size:13px}}
@media(max-width:760px){{.kpis{{grid-template-columns:repeat(2,1fr)}} main{{padding:18px 12px}}}}
</style></head><body><main><header><span class='tag'>Synthetic dataset · batch monitoring</span>
<h1>Network telemetry overview</h1><p>Validated probe samples, operational trends, and ingestion quality.</p></header>
<div class='kpis'>{kpis}</div>
<section><h2>Site performance</h2><p>Sites ordered by sample-based availability, lowest first.</p>
<table><thead><tr><th scope='col'>Site</th><th scope='col'>Devices</th><th scope='col'>Samples</th><th scope='col'>Down</th><th scope='col'>Availability</th><th scope='col'>Avg. latency</th><th scope='col'>Avg. loss</th></tr></thead><tbody>{site_rows}</tbody></table></section>
<section><h2>Daily trend</h2><p>Availability bars use a fixed 0–100% scale. Latency averages include successful samples only.</p>
<table><thead><tr><th scope='col'>UTC date</th><th scope='col'>Samples</th><th scope='col'>Down</th><th scope='col'>Availability</th><th scope='col'>Avg. latency</th></tr></thead><tbody>{daily_rows}</tbody></table></section>
<section><h2>Data quality</h2><div class='quality'>
<div><span>Batch runs</span><strong>{quality['runs']}</strong></div>
<div><span>Input rows</span><strong>{quality['total']:,}</strong></div>
<div><span>Inserted</span><strong>{quality['inserted']:,}</strong></div>
<div><span>Duplicates</span><strong>{quality['duplicates']:,}</strong></div>
<div><span>Rejected</span><strong>{quality['rejected']:,}</strong></div></div>
<h3>Rejected rows by reason</h3><table><thead><tr><th scope='col'>Reason</th><th scope='col'>Count</th></tr></thead>
<tbody>{reason_rows}</tbody></table></section>
<footer>Availability = successful probes / all validated probes; not measured continuous uptime. All demo observations are generated, not real infrastructure data.</footer></main></body></html>"""
    output.parent.mkdir(parents=True, exist_ok=True)
    temp = output.with_suffix(output.suffix + ".tmp")
    temp.write_text(html, encoding="utf-8")
    temp.replace(output)
    return {"overall": overall, "quality": quality, "sites": sites}
