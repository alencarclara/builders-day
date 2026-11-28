"""Cliente da API v2 do Fogo Cruzado (via oficial, com a conta do time).

Documentação: https://api.fogocruzado.org.br/docs
- Login em POST /auth/login com email e password; token JWT em data.accessToken, válido por
  data.expiresIn segundos. Enviado como "Authorization: Bearer <token>".
- GET /occurrences filtra por estado (idState, vindo de GET /states) e datas (initialdate,
  finaldate, AAAA-MM-DD), com páginas (page, take, pageMeta.hasNextPage). Não filtra por raio:
  a plataforma guarda tudo no cache e filtra a distância no banco.

Tempo limite e nova tentativa em toda chamada. Registro ruidoso (sem coordenada, hora
inválida, duplicado) é descartado com uma linha de log e a busca segue (REGRAS, seção 4).
"""
from __future__ import annotations

import logging
import os
import time
import unicodedata
from datetime import datetime, timedelta, timezone
from typing import Any

import httpx

from app.contratos import Tiroteio

log = logging.getLogger(__name__)

URL_BASE = "https://api-service.fogocruzado.org.br/api/v2"
ESTADO = "Rio de Janeiro"
FUSO_BRASILIA = timezone(timedelta(hours=-3))
POR_PAGINA = 200  # testado na API real em 28/11
MAX_PAGINAS = 30
TENTATIVAS = 3
TEMPO_LIMITE_S = 10.0

# As datas vêm com sufixo "Z", mas são horário de Brasília. A documentação diz: "Todas as datas e
# horários retornados pela API estão agora no fuso horário de Brasília". Indício na chamada real
# (28/11): as ações policiais de 24/01/2025 ficam entre 04:30 e 07:40 lidas assim, e entre 01:30 e
# 04:40 se fossem UTC. Se um registro de horário conhecido mostrar o contrário, voltar para False.
Z_E_HORA_DE_BRASILIA = True


class ErroFogoCruzado(Exception):
    """A API não respondeu como esperado. A plataforma cai para o cache."""


def _sem_acento(texto: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", texto) if unicodedata.category(c) != "Mn").lower()


def ler_data(texto: str) -> datetime:
    """Converte a data da API para UTC. Sem fuso, assume Brasília."""
    if Z_E_HORA_DE_BRASILIA and texto.endswith("Z"):
        texto = texto[:-1]
    d = datetime.fromisoformat(texto.replace("Z", "+00:00"))
    if d.tzinfo is None:
        d = d.replace(tzinfo=FUSO_BRASILIA)
    return d.astimezone(timezone.utc)


def ler_ocorrencia(o: dict[str, Any]) -> Tiroteio | None:
    """Uma ocorrência da API vira Tiroteio; None se o registro estiver sujo."""
    try:
        lat, lon = float(o["latitude"]), float(o["longitude"])
        quando = ler_data(o["date"])
    except (KeyError, TypeError, ValueError) as e:
        log.warning("ocorrência %s descartada: %s", o.get("id"), e)
        return None
    if not (-90 <= lat <= 90 and -180 <= lon <= 180) or (lat == 0 and lon == 0):
        log.warning("ocorrência %s descartada: coordenada inválida", o.get("id"))
        return None
    vitimas = o.get("victims") or []
    return Tiroteio(id=str(o["id"]), quando=quando, lat=lat, lon=lon,
                    acao_policial=bool(o.get("policeAction")), vitimas=len(vitimas))


class FogoCruzado:
    def __init__(self, email: str, senha: str, *, url_base: str = URL_BASE,
                 cliente: httpx.Client | None = None, espera_s: float = 0.5):
        self._email, self._senha = email, senha
        self._url = url_base.rstrip("/")
        self._http = cliente or httpx.Client(timeout=TEMPO_LIMITE_S)
        self._espera_s = espera_s
        self._token: str | None = None
        self._expira: float = 0.0
        self._id_estado: str | None = None

    @classmethod
    def do_ambiente(cls) -> FogoCruzado | None:
        """Cria o cliente com FOGO_CRUZADO_EMAIL e FOGO_CRUZADO_PASSWORD; None se faltar alguma."""
        email, senha = os.environ.get("FOGO_CRUZADO_EMAIL"), os.environ.get("FOGO_CRUZADO_PASSWORD")
        return cls(email, senha) if email and senha else None

    # ------------------------------------------------------------ HTTP
    def _pedir(self, metodo: str, caminho: str, *, autenticado: bool = True, **kw: Any) -> dict[str, Any]:
        ultimo: Exception | None = None
        relogou = False
        for tentativa in range(TENTATIVAS):
            if tentativa:
                time.sleep(self._espera_s * tentativa)
            headers = {"Authorization": f"Bearer {self._entrar()}"} if autenticado else {}
            try:
                r = self._http.request(metodo, self._url + caminho, headers=headers, **kw)
            except httpx.HTTPError as e:  # tempo limite, conexão recusada...
                ultimo = e
                continue
            if r.status_code == 401 and autenticado and not relogou:
                self._token, relogou = None, True  # token vencido: entra de novo uma vez
                continue
            if r.status_code == 429 or r.status_code >= 500:
                ultimo = ErroFogoCruzado(f"HTTP {r.status_code} em {caminho}")
                continue
            if r.status_code >= 400:
                raise ErroFogoCruzado(f"HTTP {r.status_code} em {caminho}: {r.text[:200]}")
            try:
                return r.json()
            except ValueError as e:
                raise ErroFogoCruzado(f"resposta que não é JSON em {caminho}") from e
        raise ErroFogoCruzado(f"{caminho} falhou {TENTATIVAS} vezes: {ultimo}")

    def _entrar(self) -> str:
        if self._token and time.monotonic() < self._expira - 60:
            return self._token
        corpo = self._pedir("POST", "/auth/login", autenticado=False,
                            json={"email": self._email, "password": self._senha})
        dados = corpo.get("data") or {}
        if not dados.get("accessToken"):
            raise ErroFogoCruzado("login sem accessToken na resposta")
        self._token = dados["accessToken"]
        self._expira = time.monotonic() + float(dados.get("expiresIn") or 3600)
        return self._token

    # ------------------------------------------------------------ consultas
    def id_estado(self) -> str:
        if self._id_estado is None:
            for e in self._pedir("GET", "/states").get("data") or []:
                if _sem_acento(e.get("name", "")) == _sem_acento(ESTADO):
                    self._id_estado = e["id"]
                    break
            else:
                raise ErroFogoCruzado(f"estado '{ESTADO}' não encontrado em /states")
        return self._id_estado

    def buscar(self, desde: datetime, ate: datetime) -> list[Tiroteio]:
        """Tiroteios no estado do Rio entre `desde` e `ate`, já limpos e sem repetição."""
        params = {"idState": self.id_estado(), "order": "ASC", "take": POR_PAGINA,
                  "initialdate": desde.astimezone(FUSO_BRASILIA).date().isoformat(),
                  "finaldate": ate.astimezone(FUSO_BRASILIA).date().isoformat()}
        vistos: dict[str, Tiroteio] = {}
        for pagina in range(1, MAX_PAGINAS + 1):
            corpo = self._pedir("GET", "/occurrences", params={**params, "page": pagina})
            for o in corpo.get("data") or []:
                t = ler_ocorrencia(o)
                if t is None:
                    continue
                if t.id in vistos:
                    log.info("ocorrência %s repetida; mantida a primeira", t.id)
                    continue
                if desde <= t.quando <= ate:
                    vistos[t.id] = t
            if not (corpo.get("pageMeta") or {}).get("hasNextPage"):
                break
        else:
            log.warning("Fogo Cruzado: parei em %d páginas; a janela pode estar incompleta", MAX_PAGINAS)
        return list(vistos.values())
