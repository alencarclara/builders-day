# Plano da plataforma (Clara)

Frente: backend sem o agente. Pastas: `backend/app/api/`, `clientes/`, `db/`, `relogio.py`, `contratos.py` (junto com a Milena), `Dockerfile`, `docker-compose.yml`, `.env.example`.
Divisão do time: PLANO, seção 3. Regras: REGRAS.md. Rotas: PLANO 2.5.

## Combinados com o time

| Com quem | O quê | Até |
|---|---|---|
| Milena | `contratos.py`: esquema do banco, funções que a plataforma oferece, entradas do agente | 12h15 |
| Milena | Quem chama o quê: Clara expõe `db.*`, `clientes.*`, `relogio.agora()`; Milena expõe `agente.executar`, `agente.retomar`, `agente.continuar_decisao`, `regra.avaliar`, `backtest.rodar` | 12h15 |
| Marcell | `Dockerfile` e `PORT` prontos para ele ligar o Railway; lista de variáveis do `.env.example`; volume montado em `/data` | 12h15 |
| Marcell | Mock JSON de cada rota da seção 2.5 em `backend/app/api/mocks/` para o front começar | 12h45 |
| Time | Quem faz os dados (CNES, gabarito, pacientes fictícios) e quem cria as contas Google, Resend e Twilio | agora |
| Time | Proposta: a Clara faz a parte do Fogo Cruzado em `scripts/preparar_dados.py` (cache de 24/01/2025), porque usa o mesmo cliente. CNES, gabarito e pacientes ficam com quem pegar os dados | agora |

### Decisões que proponho para fechar os buracos da divisão

- **Agendador da reavaliação (APScheduler):** plataforma. O job chama `agente.executar(gatilho="reavaliacao")`.
- **Carga de `data/` no SQLite na subida:** plataforma. Quem faz os dados entrega os arquivos com os campos combinados no `contratos.py`.
- **Trava de envio** ("nada sai em alto ou crítico sem aprovação" e limite por destinatário): dentro de `clientes/avisos.py`, que consulta o status da decisão. A ferramenta `enviar_aviso` da Milena só chama esse módulo e não consegue contornar a trava.
- **Aprovar ou mudar o nível dispara a fase B:** a rota chama `agente.continuar_decisao(decisao_id, nivel, gerente)`.
- **Cliente da Anthropic (`clientes/anthropic.py`):** Milena, junto com o cliente falso dos testes.
- **Execução do agente fora da requisição:** `POST /relatos` grava, cria a execução e devolve `execucao_id` na hora; o agente roda numa thread de fundo. O front acompanha pelo SSE.

## O que as regras do evento pedem desta frente

Fontes: README do evento, transcrição da abertura e o PDF do projeto.

- **O júri pergunta sobre o código.** Quem não entende o que construiu perde ponto em Engenharia. A IA ajuda, mas cada módulo daqui precisa ser explicável pela Clara: por que SQLite, como funciona a reserva, onde fica a trava.
- **Commits depois das 17h30 não valem**, nem os de agente. O código congela às 17h00.
- **Um terceiro testa sozinho, no deploy.** Toda rota precisa responder com dado útil mesmo sem chave de API: devolve `origem: cache` ou `sintetico`, nunca 500.
- **Engenharia nota 4 pede dado ruidoso; nota 5 pede integração e generalização.** `GET /decisoes.csv` e o registro de decisões são o gancho de integração com a Plataforma Digital AMS da Cruz Vermelha (PDF, p. 6). Diga isso no README.
- **O PDF prevê "rodar para todas as unidades a cada atualização do Fogo Cruzado"** e "registro atrasado dispara reavaliação". Esse coletor é da plataforma (P2, só se sobrar).

## Blocos

### Até 12h15: esqueleto no ar
- [ ] `backend/app/main.py` com FastAPI, servindo `frontend/` como estático
- [ ] `GET /saude` devolvendo versão e o status de cada serviço externo (`ao_vivo`, `cache`, `sem_chave`)
- [ ] `relogio.py`: `agora()` em UTC, modo real e modo simulado (`definir_simulado(inicio, velocidade)`)
- [ ] `Dockerfile` (Python 3.12 slim, `uvicorn` na `PORT`), `docker-compose.yml` com recarga e `./data` montado, `.dockerignore`, `.env.example`
- [ ] `requirements.txt` e linha em "O que veio pronto" do README para cada biblioteca
- [ ] `backend/tests/` com `pytest` rodando no Docker (um teste de `/saude`)
- [ ] `contratos.py` combinado com a Milena
- [ ] Push e aviso ao Marcell para ligar o Railway

### Até 13h00: protótipo
- [ ] `db/`: esquema SQLite (unidades, tiroteios_cache, relatos, agenda, execucoes, passos_agente, decisoes, pendencias, avisos). Decisões e passos só recebem acréscimos
- [ ] `db/`: `salvar_passo`, `salvar_decisao`, `decisao_vigente`, `listar_unidades`, `salvar_relato` e o que mais o contrato pedir; fixture de banco em memória para os testes da Milena
- [ ] Carga de `data/` na subida (com arquivos de exemplo até os dados reais chegarem)
- [ ] `clientes/fogo_cruzado.py`: `buscar(lat, lon, raio_m, desde, ate)` com tempo limite, nova tentativa e gravação no cache; resposta marcada com `origem`
- [ ] Rotas: `POST /relatos`, `GET /painel`, `GET /decisoes/{id}`, `POST /decisoes/{id}/aprovar|mudar|descartar`
- [ ] Junção com o agente da Milena e teste no deploy

### Até 14h30: rastro e pendências
- [ ] `GET /execucoes/{id}/stream` (SSE lendo `passos_agente`)
- [ ] `GET /pendencias`, `POST /pendencias/{id}/responder` chamando `agente.retomar`
- [ ] `GET /avisos` (caixa de saída)
- [ ] Idempotência: o mesmo gatilho gera uma única execução
- [ ] Limites de custo: 40 execuções por hora no total e 10 por IP, em toda rota que chama o modelo ou envia aviso

### Até 15h30: P0 completo
- [ ] Dado ruidoso no cliente do Fogo Cruzado: duplicado, sem coordenada ou hora inválida é descartado com log
- [ ] Reserva do Fogo Cruzado: API fora → cache com `origem: cache`; `/saude` mostra isso
- [ ] `clientes/avisos.py` com Resend e Twilio, a trava de envio e a reserva "não enviado"
- [ ] Testes de cada cliente com respostas falsas (fora do ar, tempo limite, dado sujo)

### Até 16h30: P1
- [ ] `clientes/maps.py`: geocodificação (para `localizar`) e rota em transporte público, com limite por execução e reserva em linha reta
- [ ] Agendador da reavaliação
- [ ] `POST /replay/iniciar` (relógio simulado) e `GET /replay/placar` chamando `backtest.rodar`
- [ ] `GET /decisoes.csv`

### 16h30–17h00: congelar
- [ ] Teste no deploy numa aba anônima, seguindo o README
- [ ] `git log -p | grep -i key` sem nada
- [ ] `.env.example` e "O que veio pronto" do README em dia

## Se atrasar, corta nesta ordem
1. Google Maps (a sugestão cai para a clínica mais próxima em linha reta). Se a conta Google não sair, a reserva do PDF é a API de GPS dos ônibus da Prefeitura (`its.mobilidade.rio`, sem credencial)
2. SMS (fica só o e-mail)
3. Exportação CSV
4. Agendador (reavaliação só manual pelo `POST /avaliacao/rodar`)

O que nunca se corta: `/saude`, cache do Fogo Cruzado, rótulo `origem`, aprovação em alto ou crítico, registro dos passos.
