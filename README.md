# builders-day
## O que veio pronto

Bibliotecas e serviços de terceiros usados (o restante do código foi escrito no evento):

- [OpenRouter](https://openrouter.ai): serviço por onde passam as chamadas de modelo dos agentes (Claude Opus 5.5).
- [FastAPI](https://pypi.org/project/fastapi/): framework das rotas da API.
- [Uvicorn](https://pypi.org/project/uvicorn/): servidor que roda a aplicação.
- [Docker](https://hub.docker.com/_/python): imagem oficial `python:3.12-slim`.
- [httpx](https://pypi.org/project/httpx/): cliente HTTP usado para chamar o OpenRouter.
- [anthropic](https://pypi.org/project/anthropic/): SDK oficial da API do Claude, mantido como caminho de reserva (`AGENTE_PROVEDOR=anthropic`).
- [PyYAML](https://pypi.org/project/PyYAML/): leitura dos limites da regra-guarda (`regra.yaml`).
- [tzdata](https://pypi.org/project/tzdata/): fuso horário de Brasília.
- [pytest](https://pypi.org/project/pytest/): testes.
- [Fogo Cruzado, API v2](https://api.fogocruzado.org.br/docs): registros de tiroteios, consultados com a conta do time. Os de 23 a 25/01/2025 estão em `data/validacao/`, baixados por `scripts/preparar_validacao.py`.
- [OpenStreetMap / Nominatim](https://nominatim.openstreetmap.org): coordenadas das Clínicas da Família usadas na Validação (dados © colaboradores do OpenStreetMap, licença ODbL).
- Gabarito da Validação: o que seis unidades fizeram em 24/01/2025, digitado à mão a partir de reportagem da CNN Brasil.
