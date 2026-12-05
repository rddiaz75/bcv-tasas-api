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


@app.get("/", response_class=HTMLResponse)
def read_root():
    """Vista principal minimalista con fecha y precios actuales al inicio."""
    latest = get_latest_rate()
    if latest is None:
        return HTMLResponse(
            "<h1>BCV Tasas API</h1><p>Aún no hay tasas registradas.</p>",
            status_code=200,
        )
    return HTMLResponse(
        f"""<!DOCTYPE html>
<html lang="es">
<head><meta charset="utf-8"><title>BCV Tasas API</title></head>
<body style="font-family:system-ui,sans-serif;max-width:480px;margin:40px auto;padding:0 16px;line-height:1.6">
  <p><strong>Fecha:</strong> {latest['fecha_hora']}</p>
  <p><strong>Dólar (USD):</strong> {latest['usd']:.4f} Bs.</p>
  <p><strong>Euro (EUR):</strong> {latest['eur']:.4f} Bs.</p>
  <hr>
  <p>
    <a href="/api/tasas/actual">/api/tasas/actual</a> |
    <a href="/api/tasas/historial">/api/tasas/historial</a> |
    <a href="/api/tasas/actualizar">Actualizar ahora</a> |
    <a href="/docs">/docs</a>
  </p>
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
