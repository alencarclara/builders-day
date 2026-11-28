# builders-day
## O que veio pronto

Bibliotecas e serviços de terceiros usados (o restante do código foi escrito no evento):


- [OpenRouter](https://openrouter.ai): por onde passam as chamadas das partes mais simples do agente (fase B e comentário do placar), em modelos de empresas chinesas: `z-ai/glm-5.3`, com `deepseek/deepseek-v4.1-flash` e `qwen/qwen3.8-flash` de reserva.
- [FastAPI](https://pypi.org/project/fastapi/): framework das rotas da API.
- [Uvicorn](https://pypi.org/project/uvicorn/): servidor que roda a aplicação.
- [Docker](https://hub.docker.com/_/python): imagem oficial `python:3.12-slim`.
- [httpx](https://pypi.org/project/httpx/): cliente HTTP usado para chamar o OpenRouter.
- [anthropic](https://pypi.org/project/anthropic/): SDK oficial da API do Claude. A fase A do agente, que pensa o nível de risco, roda no Claude Opus 5.5 por ela.
- [PyYAML](https://pypi.org/project/PyYAML/): leitura dos limites da regra-guarda (`regra.yaml`).
- [tzdata](https://pypi.org/project/tzdata/): fuso horário de Brasília.
- [pytest](https://pypi.org/project/pytest/): testes.
- [CNES, dados abertos do Ministério da Saúde](https://apidadosabertos.saude.gov.br/cnes/estabelecimentos): unidades públicas de saúde do Rio em `data/unidades.csv` (cópia em `data/fontes/`, gerada por `scripts/preparar_dados.py`). Horário de abertura e serviços por tipo são suposições do time.
- [Fogo Cruzado, API v2](https://api.fogocruzado.org.br/docs): os 18 tiroteios de 24/01/2025 em `data/tiroteios_2025-01-24.json`, convertidos para UTC.
- Gabarito de 24/01/2025 em `data/gabarito_2025-01-24.csv`: digitado à mão da matéria da CNN Brasil do dia; a equivalência com os níveis é inferência do time.
- Agenda do dia em `data/agenda.csv`: **fictícia**, gerada por `scripts/gerar_agenda.py` com semente fixa (8 atendimentos por Clínica da Família, pacientes identificados só como "Paciente 12").
- [GTFS planejado da SMTR](https://github.com/jucmaluco/builders-day-rio): `data/gtfs_schedule.zip`, do repositório do evento. Base de `app/clients/transito.py`, a rota de ônibus sem chave (linha direta, horário programado, `origem: historico`).
- [OpenStreetMap / Nominatim](https://nominatim.openstreetmap.org): localiza o lugar citado num relato, perto da unidade (`app/clients/geocodificacao.py`). Dados © colaboradores do OpenStreetMap, licença ODbL. Sem chave; uma consulta por segundo, com cache.

## Remarcação pelo paciente

Quando uma unidade fecha, o agente oferece remarcação a quem ficou sem atendimento: grava na caixa de saída um aviso com um link de uso único (`/r/<código>`). Na página, o paciente escolhe um dos próximos horários livres, pede outra clínica próxima ou diz que não consegue. A escolha volta ao agente, que grava a nova data, encaminha o paciente ou aciona a equipe. Pacientes e agenda são fictícios. Próximos passos: agenda real da unidade, envio por SMS e e-mail, lembretes. Detalhes em `docs/REMARCACAO.md`.

## Avisos por e-mail e SMS (para quem testa)

Ao enviar um relato, informe o seu e-mail (e, se quiser, o celular) no campo "Receber os avisos deste teste". Os avisos que o agente redigir para aquele teste chegam a esse contato, marcados como TESTE. Os pacientes são fictícios e nunca recebem nada.

- **E-mail:** chega a qualquer endereço.
- **SMS:** estamos na conta gratuita (trial) da Twilio, que só permite enviar mensagens prontas dela (texto fixo em inglês), sem o nosso aviso nem o link. **Por isso, apenas o e-mail será enviado.** O SMS aparece na caixa de saída como "não enviado (conta trial)", sem erro. Com o upgrade da conta (`TWILIO_TRIAL=0`), o SMS passa a levar o aviso ao paciente com o link.
- Todos os avisos, inclusive o link de remarcação do paciente, ficam na caixa de saída da tela, com o link clicável.
- Nada é enviado antes de o gerente aprovar uma decisão de nível alto ou crítico, e há limite de envios por contato e por hora.
