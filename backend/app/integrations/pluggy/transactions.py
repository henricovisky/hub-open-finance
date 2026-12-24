"""
Subcliente da API Pluggy para consulta de transações (`/v2/transactions`).

Implementa listagem paginada com parsing da query string do cursor `next`
retornado pela API v2 e iterador assíncrono completo por conta.
"""

from datetime import date
from typing import AsyncIterator, Optional, Union
from urllib.parse import parse_qsl, urlparse
from app.integrations.pluggy.schemas import PluggyTransaction, PluggyV2TransactionPage


class TransactionsClient:
    """Cliente de consulta e iteração paginada de transações na API v2 da Pluggy."""

    def __init__(self, request_fn):
        """Inicializa o subcliente recebendo a função `request` autenticada do `PluggyClient`."""
        self._request = request_fn

    async def list(
        self,
        account_id: str,
        from_date: Optional[Union[date, str]] = None,
        to_date: Optional[Union[date, str]] = None,
        cursor: Optional[str] = None,
    ) -> PluggyV2TransactionPage:
        """
        Consulta transações paginadas por cursor de uma conta usando a API v2 da Pluggy.
        Endpoint documentado: GET /v2/transactions
        
        O cursor retornado pela API v2 já vem como query string completa 
        (ex: "?accountId=...&after=..."). Precisamos fazer parse e mesclar 
        aos parâmetros em vez de enviar como parâmetro "cursor".
        """
        params: dict = {
            "accountId": account_id,
        }
        if from_date:
            params["from"] = from_date.isoformat() if hasattr(from_date, "isoformat") else str(from_date)
        if to_date:
            params["to"] = to_date.isoformat() if hasattr(to_date, "isoformat") else str(to_date)

        if cursor:
            # Cursor v2 vem como "?accountId=...&after=..." ou "after=..."
            # Faz parse e mescla aos params
            if cursor.startswith("?"):
                cursor = cursor[1:]
            if "=" in cursor:
                parsed = dict(parse_qsl(cursor, keep_blank_values=True))
                params.update(parsed)
            else:
                # Fallback: cursor simples (não query string completa)
                params["cursor"] = cursor

        data = await self._request("GET", "/v2/transactions", params=params)
        return PluggyV2TransactionPage.model_validate(data)

    async def iterate(
        self,
        account_id: str,
        from_date: Optional[Union[date, str]] = None,
        to_date: Optional[Union[date, str]] = None,
    ) -> AsyncIterator[PluggyTransaction]:
        """
        Iterador assíncrono que percorre todas as transações da conta utilizando
        paginação automática baseada em cursor (/v2/transactions).
        """
        cursor: Optional[str] = None
        while True:
            page = await self.list(
                account_id=account_id,
                from_date=from_date,
                to_date=to_date,
                cursor=cursor,
            )

            for tx in page.results:
                yield tx

            # Interrompe o loop quando não houver próximo cursor ou a página vier vazia
            if not page.next or not page.results:
                break

            cursor = page.next
