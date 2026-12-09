import logging
from contextlib import asynccontextmanager
from datetime import datetime
from zoneinfo import ZoneInfo

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse

from database import get_latest_rate, get_rate_history, init_db, save_rate
from scraper import fetch_bcv_rates

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("bcv_api")

CARACAS_TZ = ZoneInfo("America/Caracas")
scheduler = AsyncIOScheduler(timezone=CARACAS_TZ)


def now_caracas_iso() -> str:
    """Retorna la fecha y hora actual de Venezuela en formato ISO 8601."""
    return datetime.now(CARACAS_TZ).replace(microsecond=0).isoformat()


async def auto_update_rates() -> None:
    """Actualización automática cada 10 minutos entre 4:00 PM y 6:30 PM (America/Caracas)."""
    logger.info("Ejecutando actualización automática programada del BCV...")
    rates = await fetch_bcv_rates()
    if rates:
        usd, eur, fecha_valor = rates
        timestamp = fecha_valor or now_caracas_iso()
        save_rate(usd, eur, timestamp)
        logger.info("Tasa actualizada -> USD: %.4f | EUR: %.4f (%s)", usd, eur, timestamp)
    else:
        logger.warning("No se pudo obtener la tasa del BCV en la actualización programada")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()

    # Si la base está vacía o no tiene registro del día actual, consulta el BCV al iniciar.
    latest = get_latest_rate()
    today_ve = datetime.now(CARACAS_TZ).date().isoformat()
    if latest is None or latest["fecha_hora"][:10] < today_ve:
        initial_rates = await fetch_bcv_rates()
        if initial_rates:
            usd, eur, fecha_valor = initial_rates
            save_rate(usd, eur, fecha_valor or now_caracas_iso())
            logger.info("Tasa inicial cargada -> USD: %.4f | EUR: %.4f", usd, eur)

    # Actualización automática cada 10 minutos de 4:00 PM a 5:50 PM (America/Caracas)
    scheduler.add_job(
        auto_update_rates,
        CronTrigger(hour="16-17", minute="*/10", timezone=CARACAS_TZ),
        id="bcv_auto_update_16_17",
        replace_existing=True,
    )
    # Actualización automática cada 10 minutos de 6:00 PM a 6:30 PM (America/Caracas)
    scheduler.add_job(
        auto_update_rates,
        CronTrigger(hour=18, minute="0,10,20,30", timezone=CARACAS_TZ),
        id="bcv_auto_update_18",
        replace_existing=True,
    )
    scheduler.start()
    logger.info("Scheduler iniciado en zona horaria America/Caracas")

    try:
        yield
    finally:
        scheduler.shutdown(wait=False)


app = FastAPI(
    title="BCV Tasas API",
    description="API minimalista de tasas oficiales USD y EUR del BCV",
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["GET"],
    allow_headers=["*"],
)


def _format_ve_number(value: float) -> str:
    """Formatea un float al estilo numérico venezolano (ej. 1.013,2544)."""
    return f"{value:,.4f}".replace(",", "_").replace(".", ",").replace("_", ".")


def _format_ve_datetime(iso_str: str) -> str:
    """Formatea fecha ISO 8601 a DD/MM/YYYY (o con hora si aplica)."""
    dt = datetime.fromisoformat(iso_str)
    if dt.hour == 0 and dt.minute == 0 and dt.second == 0:
        return dt.strftime("%d/%m/%Y")
    return dt.strftime("%d/%m/%Y %I:%M %p")


@app.get("/", response_class=HTMLResponse)
def read_root():
    """Vista principal con el formato oficial SUNDDE / BCV."""
    latest = get_latest_rate()
    if latest is None:
        return HTMLResponse(
            "<h1>BCV Tasas API</h1><p>Aún no hay tasas registradas.</p>",
            status_code=200,
        )

    usd_txt = _format_ve_number(latest["usd"])
    eur_txt = _format_ve_number(latest["eur"])
    fecha_txt = _format_ve_datetime(latest["fecha_hora"])

    return HTMLResponse(
        f"""<!DOCTYPE html>
<html lang="es">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Cartel BCV – Formato SUNDDE</title>
  <style>
    * {{ box-sizing: border-box; margin: 0; padding: 0; }}
    body {{
      font-family: 'Segoe UI', system-ui, -apple-system, sans-serif;
      background: #e9ecf2;
      color: #1a2b5c;
      min-height: 100vh;
      display: flex;
      flex-direction: column;
      align-items: center;
      justify-content: center;
      padding: 24px 12px;
    }}
    .poster {{
      width: 100%;
      max-width: 680px;
      background: linear-gradient(160deg, #ffffff 0%, #f3f5f8 60%, #e9edf3 100%);
      border-radius: 6px;
      box-shadow: 0 10px 30px rgba(26, 43, 92, 0.14);
      overflow: hidden;
      position: relative;
    }}
    .content {{ padding: 32px 36px 20px; }}
    .header {{
      display: flex;
      justify-content: space-between;
      align-items: center;
      margin-bottom: 22px;
    }}
    .brand-sundde {{
      display: flex;
      align-items: center;
      gap: 10px;
      font-weight: 800;
      font-size: 26px;
      letter-spacing: 0.5px;
      color: #1a2b5c;
    }}
    .brand-bcv {{
      width: 72px;
      height: 72px;
      border: 3px solid #1a2b5c;
      border-radius: 50%;
      display: flex;
      align-items: center;
      justify-content: center;
      font-weight: 800;
      font-size: 20px;
      letter-spacing: 1px;
      box-shadow: inset 0 0 0 4px #ffffff, inset 0 0 0 6px #1a2b5c;
    }}
    .legal {{
      text-align: center;
      font-size: 14px;
      font-weight: 700;
      line-height: 1.45;
      margin-bottom: 26px;
      color: #1a2b5c;
    }}
    .main-grid {{
      display: grid;
      grid-template-columns: 165px 1fr;
      gap: 20px;
      align-items: center;
      margin-bottom: 24px;
    }}
    .qr-box {{
      text-align: center;
    }}
    .qr-frame {{
      border: 2.5px solid #1a2b5c;
      border-radius: 10px;
      padding: 8px;
      background: #ffffff;
      display: inline-block;
      margin-bottom: 6px;
    }}
    .qr-caption {{
      font-size: 11px;
      font-weight: 800;
      font-style: italic;
      line-height: 1.25;
      text-transform: uppercase;
    }}
    .rates-table {{
      width: 100%;
      border-collapse: collapse;
    }}
    .rates-table td.label {{
      font-size: 18px;
      font-weight: 800;
      padding: 12px 14px 12px 0;
      white-space: nowrap;
      width: 110px;
    }}
    .rates-table td.value {{
      border: 2.5px solid #1a2b5c;
      background: rgba(255, 255, 255, 0.78);
      font-size: 24px;
      font-weight: 800;
      text-align: center;
      padding: 10px 14px;
      letter-spacing: 0.4px;
    }}
    .rates-table td.value.date-val {{
      font-size: 18px;
    }}
    .slogan {{
      text-align: center;
      font-size: 21px;
      font-weight: 900;
      font-style: italic;
      margin-bottom: 10px;
      letter-spacing: 0.5px;
    }}
    .flag-ribbon {{
      width: 100%;
      display: block;
      height: 54px;
    }}
    .footer {{
      background: #ffffff;
      padding: 10px 36px 14px;
      display: flex;
      align-items: center;
      gap: 14px;
      font-size: 11px;
      color: #1a2b5c;
    }}
    .footer-ministry {{
      border-left: 2px solid #1a2b5c;
      padding-left: 12px;
      line-height: 1.25;
    }}
    .footer-ministry strong {{ display: block; font-size: 12px; }}
    .toolbar {{
      margin-top: 14px;
      display: flex;
      flex-wrap: wrap;
      gap: 10px;
      justify-content: center;
      font-size: 13px;
    }}
    .toolbar a, .toolbar button {{
      background: #1a2b5c;
      color: #ffffff;
      border: none;
      border-radius: 4px;
      padding: 7px 13px;
      text-decoration: none;
      font-size: 13px;
      font-weight: 600;
      cursor: pointer;
    }}
    .toolbar a.sec, .toolbar button.sec {{
      background: #ffffff;
      color: #1a2b5c;
      border: 1px solid #1a2b5c;
    }}
    @media (max-width: 560px) {{
      .content {{ padding: 22px 18px 16px; }}
      .main-grid {{ grid-template-columns: 1fr; }}
      .rates-table td.value {{ font-size: 20px; }}
    }}
    @media print {{
      body {{ background: #ffffff; padding: 0; }}
      .poster {{ box-shadow: none; max-width: 100%; }}
      .toolbar {{ display: none; }}
    }}
  </style>
</head>
<body>
  <main class="poster">
    <div class="content">
      <header class="header">
        <div class="brand-sundde">
          <svg width="38" height="38" viewBox="0 0 64 64" aria-hidden="true">
            <polygon points="32,4 39,24 60,24 43,36 49,56 32,44 15,56 21,36 4,24 25,24" fill="#d4a017"/>
            <polygon points="32,14 37,27 51,27 40,35 44,49 32,41 20,49 24,35 13,27 27,27" fill="#1a2b5c"/>
            <polygon points="32,22 35,30 43,30 37,35 39,43 32,38 25,43 27,35 21,30 29,30" fill="#cf142b"/>
          </svg>
          <span>SUNDDE</span>
        </div>
        <div class="brand-bcv">BCV</div>
      </header>

      <p class="legal">
        &ldquo;Quienes omitan la colocación de avisos o carteles habladores que exijan en materia de administración cambiaria,
        estarán incurriendo en infracciones por Incumplimiento de Formalidades establecidas en el Artículo 46 numeral 5 de la
        LEY ORGÁNICA DE PRECIOS JUSTOS&rdquo;
      </p>

      <section class="main-grid">
        <div class="qr-box">
          <a href="https://www.sundde.gob.ve/" target="_blank" rel="noopener" class="qr-frame" title="Portal SUNDDE">
            <img src="data:image/jpeg;base64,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" width="118" height="118" alt="Código QR SUNDDE" style="display:block">
          </a>
          <div class="qr-caption">ESCANEA<br>Y DENUNCIA AQUÍ</div>
        </div>

        <table class="rates-table">
          <tr>
            <td class="label">Bs. / USD</td>
            <td class="value" id="usd-val">{usd_txt}</td>
          </tr>
          <tr>
            <td class="label">Bs. / EUR</td>
            <td class="value" id="eur-val">{eur_txt}</td>
          </tr>
          <tr>
            <td class="label">Fecha</td>
            <td class="value date-val" id="fecha-val">{fecha_txt}</td>
          </tr>
        </table>
      </section>

      <div class="slogan">&iexcl;DEFIENDE TUS DERECHOS!</div>
    </div>

    <svg class="flag-ribbon" viewBox="0 0 680 54" preserveAspectRatio="none" aria-hidden="true">
      <path d="M0,12 Q180,48 390,26 T680,4 L680,54 L0,54 Z" fill="#f7c600"/>
      <path d="M220,54 Q430,24 680,2 L680,54 Z" fill="#1a2b5c"/>
      <path d="M360,54 Q520,38 680,26 L680,54 Z" fill="#cf142b"/>
      <g fill="#ffffff" font-size="11" font-family="sans-serif">
        <text x="455" y="42">&#9733;</text>
        <text x="475" y="37">&#9733;</text>
        <text x="495" y="33">&#9733;</text>
        <text x="515" y="30">&#9733;</text>
        <text x="535" y="27">&#9733;</text>
        <text x="555" y="25">&#9733;</text>
        <text x="575" y="23">&#9733;</text>
        <text x="595" y="22">&#9733;</text>
      </g>
    </svg>

    <footer class="footer">
      <div><strong>REP&Uacute;BLICA BOLIVARIANA DE<br>VENEZUELA</strong></div>
      <div class="footer-ministry">
        Ministerio del Poder Popular de
        <strong>INDUSTRIAS Y COMERCIO NACIONAL</strong>
      </div>
    </footer>
  </main>

  <nav class="toolbar">
    <button type="button" onclick="actualizarAhora()">Actualizar ahora</button>
    <button type="button" class="sec" onclick="window.print()">Imprimir cartel</button>
    <a href="/historial" class="sec">Historial</a>
    <a href="/api/tasas/actual" class="sec">JSON Actual</a>
    <a href="/docs" class="sec">API Docs</a>
  </nav>

  <script>
    async function actualizarAhora() {{
      const btn = document.querySelector('.toolbar button');
      btn.disabled = true;
      btn.textContent = 'Actualizando...';
      try {{
        const res = await fetch('/api/tasas/actualizar');
        if (res.ok) location.reload();
        else alert('No se pudo consultar el BCV en este momento.');
      }} finally {{
        btn.disabled = false;
        btn.textContent = 'Actualizar ahora';
      }}
    }}
  </script>
</body>
</html>"""
    )


def _build_svg_chart(records_asc: list[dict]) -> str:
    """Genera un gráfico SVG ligero con la evolución de USD y EUR."""
    if not records_asc:
        return "<p style='color:#64748b'>Sin datos suficientes para graficar.</p>"

    w, h, pad_x, pad_y = 760, 220, 44, 24
    values = [r["usd"] for r in records_asc] + [r["eur"] for r in records_asc]
    v_min, v_max = min(values), max(values)
    span = (v_max - v_min) or 1.0
    n = len(records_asc)

    def pts(key: str) -> str:
        coords = []
        for idx, rec in enumerate(records_asc):
            x = pad_x + (idx * (w - 2 * pad_x) / (n - 1)) if n > 1 else w / 2
            y = h - pad_y - ((rec[key] - v_min) / span) * (h - 2 * pad_y)
            coords.append(f"{x:.1f},{y:.1f}")
        return " ".join(coords)

    usd_pts = pts("usd")
    eur_pts = pts("eur")
    return f"""
    <svg viewBox="0 0 {w} {h}" style="width:100%;height:auto;display:block">
      <line x1="{pad_x}" y1="{pad_y}" x2="{w - pad_x}" y2="{pad_y}" stroke="#e2e8f0" stroke-dasharray="4 4"/>
      <line x1="{pad_x}" y1="{h / 2:.1f}" x2="{w - pad_x}" y2="{h / 2:.1f}" stroke="#e2e8f0" stroke-dasharray="4 4"/>
      <line x1="{pad_x}" y1="{h - pad_y}" x2="{w - pad_x}" y2="{h - pad_y}" stroke="#e2e8f0"/>
      <text x="6" y="{pad_y + 4}" font-size="11" fill="#64748b">{_format_ve_number(v_max)}</text>
      <text x="6" y="{h - pad_y}" font-size="11" fill="#64748b">{_format_ve_number(v_min)}</text>
      <polyline fill="none" stroke="#1a2b5c" stroke-width="2.5" points="{usd_pts}"/>
      <polyline fill="none" stroke="#d97706" stroke-width="2.5" points="{eur_pts}"/>
    </svg>"""


@app.get("/historial", response_class=HTMLResponse)
def read_history_dashboard():
    """Dashboard visual con KPIs, gráfico SVG y tabla de los últimos 30 registros."""
    records = get_rate_history(limit=30)
    latest = records[0] if records else None
    prev = records[1] if len(records) > 1 else None

    usd_now = _format_ve_number(latest["usd"]) if latest else "--"
    eur_now = _format_ve_number(latest["eur"]) if latest else "--"
    fecha_now = _format_ve_datetime(latest["fecha_hora"]) if latest else "--"

    def _delta_text(key: str) -> str:
        if not latest or not prev:
            return "Sin variación previa"
        diff = latest[key] - prev[key]
        sign = "+" if diff > 0 else ""
        return f"{sign}{_format_ve_number(diff)} Bs. vs anterior"

    chart_svg = _build_svg_chart(list(reversed(records)))
    rows_html = "".join(
        f"<tr>"
        f"<td>{_format_ve_datetime(r['fecha_hora'])}</td>"
        f"<td class='num'>{_format_ve_number(r['usd'])}</td>"
        f"<td class='num'>{_format_ve_number(r['eur'])}</td>"
        f"<td class='mono'>{r['fecha_hora']}</td>"
        f"</tr>"
        for r in records
    ) or "<tr><td colspan='4' style='text-align:center;color:#64748b'>Sin registros todavía</td></tr>"

    return HTMLResponse(
        f"""<!DOCTYPE html>
<html lang="es">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Dashboard Historial BCV</title>
  <style>
    * {{ box-sizing: border-box; margin: 0; padding: 0; }}
    body {{
      font-family: 'Segoe UI', system-ui, -apple-system, sans-serif;
      background: #f1f5f9;
      color: #0f172a;
      padding: 24px 16px;
    }}
    .wrap {{ max-width: 920px; margin: 0 auto; }}
    .topbar {{
      display: flex;
      flex-wrap: wrap;
      justify-content: space-between;
      align-items: center;
      gap: 12px;
      margin-bottom: 20px;
    }}
    .topbar h1 {{ font-size: 22px; color: #1a2b5c; }}
    .actions {{ display: flex; flex-wrap: wrap; gap: 8px; }}
    .btn {{
      background: #1a2b5c;
      color: #fff;
      border: 1px solid #1a2b5c;
      border-radius: 6px;
      padding: 7px 12px;
      font-size: 13px;
      font-weight: 600;
      text-decoration: none;
      cursor: pointer;
    }}
    .btn.sec {{ background: #fff; color: #1a2b5c; }}
    .kpis {{
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(210px, 1fr));
      gap: 14px;
      margin-bottom: 18px;
    }}
    .card {{
      background: #fff;
      border-radius: 8px;
      padding: 16px 18px;
      box-shadow: 0 1px 4px rgba(15, 23, 42, 0.08);
    }}
    .card .lbl {{ font-size: 12px; font-weight: 700; color: #64748b; text-transform: uppercase; }}
    .card .val {{ font-size: 24px; font-weight: 800; color: #1a2b5c; margin: 4px 0; }}
    .card .sub {{ font-size: 12px; color: #475569; }}
    .chart-head {{
      display: flex;
      justify-content: space-between;
      align-items: center;
      margin-bottom: 8px;
    }}
    .legend {{ display: flex; gap: 14px; font-size: 12px; font-weight: 600; }}
    .dot-usd {{ color: #1a2b5c; }}
    .dot-eur {{ color: #d97706; }}
    table {{ width: 100%; border-collapse: collapse; margin-top: 8px; font-size: 14px; }}
    th, td {{ padding: 10px 12px; border-bottom: 1px solid #e2e8f0; text-align: left; }}
    th {{ font-size: 12px; text-transform: uppercase; color: #64748b; }}
    td.num {{ font-weight: 700; font-variant-numeric: tabular-nums; }}
    td.mono {{ font-family: ui-monospace, monospace; font-size: 12px; color: #64748b; }}
  </style>
</head>
<body>
  <div class="wrap">
    <header class="topbar">
      <h1>Dashboard Historial BCV</h1>
      <div class="actions">
        <a href="/" class="btn sec">Cartel SUNDDE</a>
        <button type="button" class="btn" onclick="actualizarAhora()">Actualizar ahora</button>
        <a href="/api/tasas/historial" class="btn sec">JSON Historial</a>
      </div>
    </header>

    <section class="kpis">
      <div class="card">
        <div class="lbl">Dólar (Bs. / USD)</div>
        <div class="val">{usd_now}</div>
        <div class="sub">{_delta_text("usd")}</div>
      </div>
      <div class="card">
        <div class="lbl">Euro (Bs. / EUR)</div>
        <div class="val">{eur_now}</div>
        <div class="sub">{_delta_text("eur")}</div>
      </div>
      <div class="card">
        <div class="lbl">Fecha Valor BCV</div>
        <div class="val" style="font-size:20px">{fecha_now}</div>
        <div class="sub">{len(records)} registro(s) en historial</div>
      </div>
    </section>

    <section class="card" style="margin-bottom:18px">
      <div class="chart-head">
        <strong>Tendencia (últimos {len(records)} registros)</strong>
        <div class="legend">
          <span class="dot-usd">&#9632; USD</span>
          <span class="dot-eur">&#9632; EUR</span>
        </div>
      </div>
      {chart_svg}
    </section>

    <section class="card" style="overflow-x:auto">
      <strong>Registros recientes</strong>
      <table>
        <thead>
          <tr>
            <th>Fecha Valor</th>
            <th>Bs. / USD</th>
            <th>Bs. / EUR</th>
            <th>ISO 8601</th>
          </tr>
        </thead>
        <tbody>{rows_html}</tbody>
      </table>
    </section>
  </div>

  <script>
    async function actualizarAhora() {{
      const btn = document.querySelector('button.btn');
      btn.disabled = true;
      btn.textContent = 'Actualizando...';
      try {{
        const res = await fetch('/api/tasas/actualizar');
        if (res.ok) location.reload();
        else alert('No se pudo consultar el BCV en este momento.');
      }} finally {{
        btn.disabled = false;
        btn.textContent = 'Actualizar ahora';
      }}
    }}
  </script>
</body>
</html>"""
    )


@app.get("/api/tasas/actualizar")
async def refresh_rates():
    """Consulta el BCV en vivo y guarda un nuevo registro en SQLite."""
    rates = await fetch_bcv_rates()
    if rates is None:
        raise HTTPException(status_code=503, detail="No se pudo consultar el portal del BCV")
    usd, eur, fecha_valor = rates
    timestamp = fecha_valor or now_caracas_iso()
    save_rate(usd, eur, timestamp)
    return {"fecha_hora": timestamp, "usd": usd, "eur": eur}


@app.get("/api/tasas/actual")
def read_current_rate():
    """Devuelve el último registro oficial guardado."""
    latest = get_latest_rate()
    if latest is None:
        raise HTTPException(status_code=404, detail="Aún no hay tasas registradas")
    return latest


@app.get("/api/tasas/historial")
def read_rate_history():
    """Devuelve los últimos 30 registros del más reciente al más antiguo."""
    return get_rate_history(limit=30)


@app.get("/health")
def health_check():
    """Endpoint ligero de verificación de estado."""
    return {"status": "ok"}
