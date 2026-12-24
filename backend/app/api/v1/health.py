"""
Endpoint de verificação de saúde (health check) da API e conectividade com o banco.

Utilizado por Docker, Nginx e monitoramento para confirmar que o servidor está
operacional e capaz de executar consultas no banco de dados.
"""

from fastapi import APIRouter, Depends, status
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.database import get_db_session

router = APIRouter()


@router.get("/health", status_code=status.HTTP_200_OK)
async def health_check(db: AsyncSession = Depends(get_db_session)):
    """Verifica a integridade da API e a conectividade com o banco de dados."""
    db_status = "unhealthy"
    # Executa consulta mínima para validar conectividade real com o banco
    try:
        await db.execute(text("SELECT 1"))
        db_status = "healthy"
    except Exception as exc:
        db_status = f"error: {str(exc)}"

    is_healthy = db_status == "healthy"
    payload = {
        "status": "ok" if is_healthy else "degraded",
        "database": db_status,
    }
    # Retorna HTTP 503 quando o banco está inacessível para sinalizar indisponibilidade ao orquestrador
    status_code = status.HTTP_200_OK if is_healthy else status.HTTP_503_SERVICE_UNAVAILABLE
    return JSONResponse(content=payload, status_code=status_code)
