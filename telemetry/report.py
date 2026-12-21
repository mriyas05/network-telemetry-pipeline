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
    from datetime import date

    def short(day):
        return date.fromisoformat(day).strftime("%b %d")

    period = "No observations"
    if days:
        period = f"{days[0]['day']} — {days[-1]['day']} UTC"
    peak = max((d["down_samples"] for d in days), default=0)
    ceiling = max(5, ((peak + 4) // 5) * 5)
    bars = []
    for d in days:
        count = d["down_samples"]
        label = f"{d['day']} · {count} failed / {d['samples']} probes · {fmt(d['avg_latency_ms'], ' ms')}"
        bars.append(f"""<button class="point" aria-label="{label}" style="--h:{100*count/ceiling:.4f}%">
          <span class="track"><i class="{'peak' if count == peak and peak else ''}"><b>{count}</b></i></span>
          <small>{short(d['day'])}</small></button>""")
    ticks = "".join(f'<span>{ceiling * n // 5}</span>' for n in range(5, -1, -1))
    rows = "".join(
        f"""<tr><th scope="row">{escape(r['site'])}</th><td>{r['devices']}</td>
        <td>{r['samples']:,}</td><td>{r['down_samples']:,}</td>
        <td>{fmt(r['availability_pct'],'%')}</td><td>{fmt(r['avg_latency_ms'],' ms')}</td>
        <td>{fmt(r['avg_loss_pct'],'%')}</td></tr>""" for r in sites)
    reasons_html = "".join(
        f"<li>{escape(r['reason'])}<strong>{r['count']}</strong></li>" for r in reasons)
    metrics = (("Availability", fmt(overall["availability"], "%")),
               ("Mean latency", fmt(overall["latency"], " ms")),
               ("Failed probes", f"{overall['down'] or 0:,}"),
               ("Total probes", f"{overall['samples']:,}"))
    cards = "".join(f"<div><small>{k}</small><strong>{v}</strong></div>" for k, v in metrics)
    caption = "Select a bar for the daily breakdown."
    if peak:
        worst = next(d for d in days if d["down_samples"] == peak)
        caption = f"Peak on {short(worst['day'])} · {peak} of {worst['samples']:,} probes failed."
    elif not days:
        caption = "No probes recorded."
    html = Path(__file__).with_name("dashboard.html").read_text(encoding="utf-8")
    from string import Template
    html = Template(html).substitute(
        period=period, cards=cards, ticks=ticks, bars="".join(bars), caption=caption,
        rows=rows, reason_list=reasons_html, sites=overall["sites"],
        **{k: f"{v:,}" for k, v in quality.items()})
    output.parent.mkdir(parents=True, exist_ok=True)
    temp = output.with_suffix(output.suffix + ".tmp")
    temp.write_text(html, encoding="utf-8")
    temp.replace(output)
    return {"overall": overall, "quality": quality, "sites": sites}
