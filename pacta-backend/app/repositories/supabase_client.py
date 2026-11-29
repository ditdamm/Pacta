"""Cliente único de Supabase para el backend.

Variables de entorno:
    SUPABASE_URL               URL del proyecto (https://<ref>.supabase.co)
    SUPABASE_SERVICE_ROLE_KEY  clave service_role; solo vive en el backend
"""

from __future__ import annotations

import os
from functools import lru_cache
from typing import TYPE_CHECKING, Any, Optional

if TYPE_CHECKING:
    from supabase import Client


class ConfiguracionFaltanteError(RuntimeError):
    pass


@lru_cache(maxsize=1)
def obtener_cliente() -> Client:
    url = os.environ.get("SUPABASE_URL")
    clave = os.environ.get("SUPABASE_SERVICE_ROLE_KEY")
    if not url or not clave:
        raise ConfiguracionFaltanteError("Faltan SUPABASE_URL o SUPABASE_SERVICE_ROLE_KEY en el entorno")
    from supabase import create_client

    return create_client(url, clave)


def primera_fila(respuesta: Any) -> Optional[dict]:
    datos = respuesta.data
    if isinstance(datos, list):
        return datos[0] if datos else None
    return datos or None
