"""
Ponto de entrada principal da aplicação FastAPI do Hub Financeiro.

Responsável por configurar o ciclo de vida (logging, inicialização do banco de dados
e agendador de tarefas), habilitar CORS conforme origens permitidas, registrar o
roteador versionado da API v1 e servir os arquivos estáticos do frontend SPA.
"""

from contextlib import asynccontextmanager
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from app.api.v1.api import api_router
from app.core.config import settings
from app.core.logging import setup_logging
from app.core.init_db import init_db
from app.jobs.scheduler import shutdown_scheduler, start_scheduler


@asynccontextmanager
async def lifespan(app: FastAPI):
    """
    Gerencia o ciclo de vida (startup e shutdown) da instância FastAPI.

    Entradas:
        app: Instância da aplicação FastAPI em inicialização.

    Efeitos colaterais:
        - Configura o formato JSON do logging global conforme `settings.DEBUG`.
        - Garante criação de tabelas e seed estrutural mínimo no banco (`init_db`).
        - Inicia o APScheduler em segundo plano e o encerra no shutdown.
    """
    # Setup de logging estruturado antes de qualquer operação de inicialização
    setup_logging(level="DEBUG" if settings.DEBUG else "INFO")

    # Inicialização resiliente do banco e esquemas estruturais essenciais
    await init_db()

    # Inicia o agendador em segundo plano (em produção / dev)
    start_scheduler()
    yield
    # Encerramento gracioso para evitar interrupção abrupta de jobs em execução
    shutdown_scheduler()


app = FastAPI(
    title=settings.APP_NAME,
    description="Hub Financeiro Pessoal & Familiar (Open Finance via Pluggy)",
    version="1.0.0",
    docs_url="/docs",
    redoc_url="/redoc",
    lifespan=lifespan,
)

# Configuração de CORS dinâmico baseada na lista de origens permitidas em settings
if settings.cors_origins:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

from pathlib import Path
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse

# Registra todas as rotas da API sob o prefixo versionado (ex.: /api/v1)
app.include_router(api_router, prefix=settings.API_V1_PREFIX)

# Monta arquivos estáticos do frontend SPA Responsivo v2 buscando o diretório de build
# tanto na estrutura local quanto no layout montado em container Docker (/app/frontend)
app_root = Path(__file__).resolve().parent.parent.parent
candidates = [
    app_root / "frontend" / "dist",
    Path("/app/frontend/dist"),
    Path("/app/frontend"),
    app_root / "frontend",
    Path("frontend/dist"),
    Path("frontend"),
]

# Seleciona o primeiro diretório candidato que contenha o entrypoint index.html
static_target = None
for candidate in candidates:
    if candidate.exists() and (candidate / "index.html").exists():
        static_target = candidate
        break

if static_target:
    # Monta /assets diretamente para entrega eficiente dos bundles gerados pelo Vite
    if (static_target / "assets").exists():
        app.mount("/assets", StaticFiles(directory=str(static_target / "assets")), name="assets")

    @app.api_route("/{full_path:path}", methods=["GET", "HEAD"])
    async def serve_spa(full_path: str):
        """
        Serve arquivos estáticos existentes ou faz fallback para o `index.html` da SPA.

        Entradas:
            full_path: Caminho relativo requisitado após a raiz.

        Retorno:
            `FileResponse` com o arquivo estático correspondente, o `index.html` para
            roteamento no cliente (React Router), ou dicionário de erro caso ausente.

        Invariante:
            Rotas `/api/v1/*` têm precedência por terem sido registradas anteriormente.
        """
        # Impede que rotas de API inexistentes recebam fallback HTML 200 da SPA
        if full_path == "api" or full_path.startswith("api/"):
            raise HTTPException(status_code=404, detail="Endpoint da API não encontrado.")
        file_path = static_target / full_path
        if full_path and file_path.is_file():
            return FileResponse(file_path)
        index_file = static_target / "index.html"
        if index_file.is_file():
            return FileResponse(index_file)
        return {"error": "Frontend build not found"}


