# O que veio pronto e detalhes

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
- [React](https://react.dev) e [React DOM](https://www.npmjs.com/package/react-dom): interface da tela do gerente (`frontend/`).
- [Vite](https://vite.dev) com [@vitejs/plugin-react](https://www.npmjs.com/package/@vitejs/plugin-react): build do front para `frontend/dist`, servido pelo FastAPI.
- [TypeScript](https://www.typescriptlang.org): tipos do front e do acordo de campos com a API (`frontend/src/api.ts`).
- [MapLibre GL JS](https://maplibre.org): mapa das unidades coloridas pelo nível vigente.
- [OpenFreeMap](https://openfreemap.org) (estilo positron, dados do OpenStreetMap): mapa-base, sem chave.
- [IBM Plex](https://fonts.google.com/?query=IBM+Plex), [Inter Tight](https://fonts.google.com/specimen/Inter+Tight), [Newsreader](https://fonts.google.com/specimen/Newsreader) e [JetBrains Mono](https://fonts.google.com/specimen/JetBrains+Mono) pelo Google Fonts: tipografia do front.
- [OpenFreeMap](https://openfreemap.org) (tiles vetoriais OpenMapTiles, dados © OpenStreetMap): base do mapa do comando, do discovery e da sala, com estilo próprio do time.
- Limites de bairros do [Instituto Pereira Passos / Prefeitura do Rio](https://pgeo3.rio.rj.gov.br/arcgis/rest/services/Cartografia/Limites_administrativos/MapServer/4): `frontend/public/bairros.geojson`, só a geometria (sem nome de bairro), para o desenho do mapa.
- Foto da capa do discovery (`frontend/public/fotos/capa-penha.jpg`): imagem ilustrativa gerada por IA no Canva, marcada assim na tela.
- Fotos do discovery em `frontend/public/fotos/`, com licença livre e crédito na tela (`frontend/src/comando/fotos.ts`): Sebástian Freire / Flickr (CC BY-SA 2.0), Agência Brasil / Wikimedia Commons (domínio público), Paulo H. Carvalho / Agência Brasília (CC BY 2.0) e Passarinho / Prefeitura de Olinda (CC BY 2.0).
- [Vitest](https://vitest.dev): testes do front (`npm test`).
- [oxlint](https://oxc.rs): lint do front (`npm run lint`).
- [CNES](https://cnes.datasus.gov.br): nome e coordenadas das unidades usadas no modo de exemplo do front (`frontend/src/mock.ts`).
- [CNES, dados abertos do Ministério da Saúde](https://apidadosabertos.saude.gov.br/cnes/estabelecimentos): unidades públicas de saúde do Rio em `data/unidades.csv` (cópia em `data/fontes/`, gerada por `scripts/preparar_dados.py`). Horário de abertura e serviços por tipo são suposições do time.
- [Fogo Cruzado, API v2](https://api.fogocruzado.org.br/docs): os 18 tiroteios de 24/01/2025 em `data/tiroteios_2025-01-24.json`, convertidos para UTC.
- Gabarito de 24/01/2025 em `data/gabarito_2025-01-24.csv`: digitado à mão da matéria da CNN Brasil do dia; a equivalência com os níveis é inferência do time.
- Agenda do dia em `data/agenda.csv`: **fictícia**, gerada por `scripts/gerar_agenda.py` com semente fixa (8 atendimentos por Clínica da Família, pacientes identificados só como "Paciente 12").
- [GTFS planejado da SMTR](https://github.com/jucmaluco/builders-day-rio): `data/gtfs_schedule.zip`, do repositório do evento. Base de `app/clients/transito.py`, a rota de ônibus sem chave (linha direta, horário programado, `origem: historico`).
- [OpenStreetMap / Nominatim](https://nominatim.openstreetmap.org): localiza o lugar citado num relato, perto da unidade (`app/clients/geocodificacao.py`). Dados © colaboradores do OpenStreetMap, licença ODbL. Sem chave; uma consulta por segundo, com cache.
- [Resend](https://resend.com): envio de e-mail dos avisos para quem informa o próprio endereço no teste (`app/clients/email_resend.py`). Sem chave, o aviso fica só na caixa de saída.
- [ElevenLabs](https://elevenlabs.io): voz da ligação ao paciente (`app/clients/voz_elevenlabs.py`, modelo `eleven_flash_v2_5`). Só transforma em áudio a fala que o agente escreveu. Sem chave, a ligação usa a voz do navegador.
- [Twilio](https://www.twilio.com): discagem telefônica e reconhecimento de fala da ligação (`app/clients/telefonia_twilio.py`). O código está pronto, mas o deploy não tem as chaves: veja abaixo.

## Ligação ao paciente

Quando a unidade fecha (alto ou crítico, com a decisão valendo), o agente liga para quem perdeu o atendimento, explica, responde às perguntas e sai com o caso resolvido: horário remarcado, encaminhamento a outra unidade aberta ou equipe avisada. No deploy a ligação é **simulada no navegador** (`/ligacao/<id>`), com a voz do ElevenLabs, e a página diz que é simulação. Detalhes em `docs/LIGACAO.md`.

**Proposta de melhoria: ligação telefônica real.** O código do Twilio já está no repositório (discagem, webhooks de voz e reconhecimento de fala em português). Para ligar de verdade faltam a conta e as variáveis `TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN`, `TWILIO_FROM` e `BASE_URL`. Antes de usar com pacientes: conta paga (a de teste só liga para números verificados), conferir a assinatura dos webhooks do Twilio, e medir o reconhecimento de fala em português e o tempo de resposta numa linha real, que nunca foram testados.

## Remarcação pelo paciente

Quando uma unidade fecha, o agente oferece remarcação a quem ficou sem atendimento: grava na caixa de saída um aviso com um link de uso único (`/r/<código>`). Na página, o paciente escolhe um dos próximos horários livres, pede outra clínica próxima ou diz que não consegue. A escolha volta ao agente, que grava a nova data, encaminha o paciente ou aciona a equipe. Pacientes e agenda são fictícios. Próximos passos: agenda real da unidade, envio por SMS e e-mail, lembretes. Detalhes em `docs/REMARCACAO.md`.

**Encaminhamento a outra unidade.** A rota de ônibus é descartada quando algum ponto dela passa a até 500 m de tiroteio das últimas 3 horas, e gestantes (pré-natal) e pacientes de prioridade alta têm limite de tempo de viagem e de caminhada; sem rota que sirva, o paciente fica com a remarcação na própria unidade. Os números são proposta do time, em `backend/app/regra/regra.yaml`. Próximos passos:
- rota que contorna a área do tiroteio em vez de só descartar a linha;
- viagens com baldeação (hoje só linhas diretas);
- condição do paciente informada pelo gerente ou vinda do prontuário, no lugar da inferência pela agenda.
