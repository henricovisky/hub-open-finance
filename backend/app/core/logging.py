"""
Configuração de logging estruturado em formato JSON para saída padrão (`stdout`).

Padroniza os logs de execução da API e dos jobs em segundo plano para facilitar
coleta e filtragem em containers Docker e ferramentas de observabilidade.
"""

import json
import logging
import sys
from datetime import datetime, timezone


class JSONFormatter(logging.Formatter):
    """Formatador de log estruturado em JSON para observabilidade eficiente."""

    def format(self, record: logging.LogRecord) -> str:
        """
        Serializa um `LogRecord` do Python em uma string JSON de uma linha.

        Entradas:
            record: Registro de log emitido pelo logger.

        Retorno:
            String JSON contendo timestamp UTC, nível, mensagem, logger, módulo, linha
            e campos opcionais (`exception`, `request_id`).
        """
        log_record = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "level": record.levelname,
            "message": record.getMessage(),
            "logger": record.name,
            "module": record.module,
            "line": record.lineno,
        }
        if record.exc_info:
            log_record["exception"] = self.formatException(record.exc_info)
        if hasattr(record, "request_id"):
            log_record["request_id"] = getattr(record, "request_id")
        return json.dumps(log_record)


def setup_logging(level: str = "INFO") -> None:
    """
    Configura o logger raiz da aplicação com saída JSON em `stdout`.

    Entradas:
        level: Nível mínimo de log aceito (ex.: `"INFO"`, `"DEBUG"`).

    Efeitos colaterais:
        Substitui os handlers anteriores do `root_logger` para evitar logs duplicados.
    """
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JSONFormatter())

    root_logger = logging.getLogger()
    root_logger.setLevel(level)
    root_logger.handlers = [handler]
