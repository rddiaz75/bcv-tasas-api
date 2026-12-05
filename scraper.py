import logging
import os
import re
from typing import Optional

import httpx
from bs4 import BeautifulSoup

logger = logging.getLogger("bcv_scraper")

BCV_URL = os.getenv("BCV_URL", "https://www.bcv.org.ve/")
BCV_TIMEOUT = float(os.getenv("BCV_TIMEOUT", "15.0"))
BCV_SSL_VERIFY = os.getenv("BCV_SSL_VERIFY", "false").lower() in ("1", "true", "yes")

_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36"
    )
}


def parse_bcv_number(raw_text: str) -> float:
    """Convierte formato numérico venezolano (ej. '1.234,56') a float estándar."""
    match = re.search(r"[\d.,]+", raw_text.strip())
    if not match:
        raise ValueError(f"No se encontró un valor numérico en: {raw_text!r}")

    normalized = match.group(0).replace(".", "").replace(",", ".")
    return round(float(normalized), 4)


def _extract_currency_value(soup: BeautifulSoup, element_id: str) -> float:
    container = soup.find(id=element_id)
    if container is None:
        raise ValueError(f"Contenedor #{element_id} no encontrado en el HTML del BCV")

    strong_tag = container.find("strong")
    raw_text = strong_tag.get_text(strip=True) if strong_tag else container.get_text(strip=True)
    return parse_bcv_number(raw_text)


async def fetch_bcv_rates() -> Optional[tuple[float, float]]:
    """
    Consulta el portal del BCV y retorna (usd, eur).
    Maneja errores SSL, timeouts y errores de parseo sin detener el servidor.
    """
    try:
        async with httpx.AsyncClient(
            verify=BCV_SSL_VERIFY,
            timeout=BCV_TIMEOUT,
            headers=_HEADERS,
            follow_redirects=True,
        ) as client:
            response = await client.get(BCV_URL)
            response.raise_for_status()

        soup = BeautifulSoup(response.text, "html.parser")
        usd = _extract_currency_value(soup, "dolar")
        eur = _extract_currency_value(soup, "euro")
        return usd, eur
    except httpx.TimeoutException:
        logger.warning("Timeout al consultar %s tras %.1fs", BCV_URL, BCV_TIMEOUT)
    except httpx.HTTPError as exc:
        logger.warning("Error HTTP/SSL al consultar el BCV: %s", exc)
    except Exception as exc:
        logger.exception("Error inesperado al extraer tasas del BCV: %s", exc)

    return None
