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
        usd, eur = rates
        timestamp = now_caracas_iso()
        save_rate(usd, eur, timestamp)
        logger.info("Tasa actualizada -> USD: %.4f | EUR: %.4f (%s)", usd, eur, timestamp)
    else:
        logger.warning("No se pudo obtener la tasa del BCV en la actualización programada")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()

    # Si la base de datos está vacía al iniciar, intenta cargar una tasa inicial.
    if get_latest_rate() is None:
        initial_rates = await fetch_bcv_rates()
        if initial_rates:
            usd, eur = initial_rates
            save_rate(usd, eur, now_caracas_iso())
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
    """Formatea fecha ISO 8601 a DD/MM/YYYY HH:MM."""
    dt = datetime.fromisoformat(iso_str)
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
            <svg width="112" height="112" viewBox="0 0 29 29" shape-rendering="crispEdges" aria-label="Código QR SUNDDE">
              <rect width="29" height="29" fill="#fff"/>
              <path fill="#111" d="M1,1h7v7h-7z M2,2v5h5v-5z M3,3h3v3h-3z M21,1h7v7h-7z M22,2v5h5v-5z M23,3h3v3h-3z M1,21h7v7h-7z M2,22v5h5v-5z M3,23h3v3h-3z"/>
              <path fill="#111" d="M10,1h2v2h-2z M14,1h3v1h-3z M18,2h1v3h-1z M10,5h4v2h-4z M15,4h2v3h-2z M9,9h2v2h-2z M13,8h3v2h-3z M18,9h2v2h-2z M22,10h3v2h-3z M26,9h2v4h-2z M1,10h3v2h-3z M5,11h3v2h-3z M10,12h4v3h-4z M16,12h2v4h-2z M20,13h3v2h-3z M2,14h2v3h-2z M6,15h3v2h-3z M12,16h3v2h-3z M18,17h4v2h-4z M24,15h4v3h-4z M1,18h4v2h-4z M9,19h2v3h-2z M13,20h3v3h-3z M18,21h2v2h-2z M21,20h3v3h-3z M25,21h3v2h-3z M10,24h2v4h-2z M14,25h3v3h-3z M19,24h2v4h-2z M23,25h5v3h-5z"/>
            </svg>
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
    <a href="/api/tasas/actual" class="sec">JSON Actual</a>
    <a href="/api/tasas/historial" class="sec">Historial</a>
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


@app.get("/api/tasas/actualizar")
async def refresh_rates():
    """Consulta el BCV en vivo y guarda un nuevo registro en SQLite."""
    rates = await fetch_bcv_rates()
    if rates is None:
        raise HTTPException(status_code=503, detail="No se pudo consultar el portal del BCV")
    usd, eur = rates
    timestamp = now_caracas_iso()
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
