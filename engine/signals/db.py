"""Lectura tolerante de DATABASE_URL (la consola de Neon ofrece varios formatos para copiar)."""
import os
import re


def database_url() -> str | None:
    raw = os.environ.get("DATABASE_URL", "").strip()
    if not raw:
        return None
    # Acepta: psql 'postgresql://...'  |  DATABASE_URL="postgresql://..."  |  con comillas o saltos de línea
    m = re.search(r"postgres(?:ql)?://[^\s'\"]+", raw)
    return m.group(0) if m else raw


def describe(url: str | None) -> str:
    """Forma segura de la cadena para el log (sin usuario ni contraseña)."""
    if not url:
        return "vacía"
    m = re.match(r"(postgres(?:ql)?)://[^@]*@([^/?]+)(/[^?]*)?", url)
    return f"{m.group(1)}://***@{m.group(2)}{m.group(3) or ''}" if m else "formato no reconocido (debe empezar con postgresql://)"
