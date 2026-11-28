# Avaliação do projeto · Builders Day 1565 x TAICOR

Repositório `alencarclara/builders-day`, branch `main` (último commit `bd91cd7`, 14h30). Avaliação às 14h37 de 28/11/2026, no formato do júri. Cada nota se baseia no que foi verificado no código, no GitHub e no Railway. O que não foi verificado conta como inexistente, porque o júri também não vai procurar.

## Veredito: incompleto

Faixa provável: 72–80 se os portões e o front saírem.

Hoje o projeto **não entra entre os 5**: do jeito que está, é desclassificado. O agente é um dos mais bem feitos que um time faria em um dia, mas o júri não consegue ver nada dele.

## Desclassificação

| Portão | Situação | Evidência |
|---|---|---|
| Primeiro commit depois das 10h | OK | `2976145 2026-11-28T10:46:23-03:00 Initial commit`, só com um README de 1 linha |
| Segredos no repositório | OK | Nenhuma chave no histórico, nenhum `.env` versionado |
| **Repositório público** | **FALHA** | `gh repo view` → `"visibility":"PRIVATE"` |
| **Projeto no ar** | **FALHA** | Deploys do Railway passam (último às 14h32), mas não há domínio público; `builders-day-production.up.railway.app` responde 404 |
| README obrigatório | Incompleto | Faltam título do produto, time, trilha, problema, solução, link, exemplo de uso e como usaram a IA |

## Notas

| Critério | Nota | Evidência | Para subir |
|---|---|---|---|
| Impacto (30) | **6** | Problema real, protocolo da SMS, gabarito conferido (`data/gabarito_2025-01-24.csv`). Nada no ar, nenhum gerente com nome (PLANO, linha 57) | Link no ar com fluxo funcionando: 18. Com gerente real com nome: 22–24 |
| Fluxo agêntico (20) | **15** | Loop em que o modelo escolhe as ferramentas, freios em código, agendador de reavaliação, resposta do paciente por `/r/{token}`, passos gravados, 8 casos de ataque, backtest do agente | Passos visíveis na tela e placar regra × agente: 18–19 |
| Produto (15) | **2** | `frontend/index.html` tem 340 bytes ("tela provisória"); só a página `/r/{token}` tem interface | Front mínimo ligado às rotas: 9–11 |
| Engenharia (15) | **12** | Contratos, `clients/` com tempo limite, nova tentativa e cache, banco só de acréscimo, limites por IP e hora, teto de US$ 5/dia, Docker, CI, **189 testes passando** | README com como rodar e as escolhas: 13 |
| Ideia (10) | **8** | Decidir a abertura da unidade e cuidar do paciente afetado: ação, não só informação | Contar pelo ângulo do paciente: 9 |
| Apresentação (10) | **4** (provisória) | Sem deploy e sem front, não há demo ao vivo | Demo ao vivo, momento "uau", plano B: 8 |

Testes: `189 passed in 5.77s` (Python 3.14, fora do Docker).

## Gaps detalhados

### Fluxo agêntico: 15 de 20

Já garante os 15: o loop em que o modelo escolhe as ferramentas, os freios no código (alto e crítico pendentes, D3+, `conferir_resultado` obrigatório, teto de iterações, revisão manual com o nível da regra em `agente/loop.py`), o agendador que roda sozinho (`servicos.py:207`), a resposta do paciente que dispara a fase R, os passos gravados, os casos de ataque em `tests/casos_reais.py` e o backtest em `agente/backtest.py`.

| Gap | Evidência | O que fecha | Peso |
|---|---|---|---|
| 1. Os passos do agente não aparecem para ninguém | `GET /execucoes/{id}/stream` existe, mas o front tem 340 bytes | Mostrar o rastro ao vivo na tela (passos 1 a 10, "decidiu:") | Maior gap: +2 a 3 pts |
| 2. Tiroteio novo não acorda o agente | O prompt cita "um tiroteio novo" (`prompts/fase_a.md:12`), mas nenhum código cria `Gatilho("tiroteio", …)` | Vigia que consulta o Fogo Cruzado e dispara a fase A com registro a menos de 1 km de uma unidade, ao lado do agendador | +1 pt; é o "age sozinho" |
| 3. Nenhuma ação sai do sistema | Sem cliente de e-mail, SMS ou ligação; Resend e Twilio só aparecem em `api/health.py:27` | Um canal real com opt-in: e-mail (Resend) ou ligação (ElevenLabs) | +1 pt; vira o momento "uau" |
| 4. A qualidade das decisões não aparece | O placar (`regra/placar.py`) é só regra × gabarito | Mostrar "regra acertou X de 6, agente acertou Y de 6", com os erros | +1 pt; dá o número do pitch |

Pergunta que pode doer: a fase B roda em modelos chineses pelo OpenRouter (README). Combinar a resposta sobre confiabilidade e dados.

### Engenharia: 12 de 15

| Gap | Evidência | O que fecha | Peso |
|---|---|---|---|
| 1. Não está no ar e o README não ensina a rodar | Sem domínio público; README sem "como rodar" nem decisões | Link no ar e uma seção com como rodar, decisões e "o que falta para produção" | Maior gap |
| 2. Escala limitada a uma instância | Thread por execução; SQLite com uma conexão e trava (`db/plataforma.py:74–76`); agendador como thread no mesmo processo (`servicos.py:207`) | Saber explicar: instância única de propósito; em produção, fila, Postgres e agendador separado | Pergunta "e com 100× usuários?" |
| 3. Integração só de leitura | Lê CNES, GTFS e Fogo Cruzado; só entrega `GET /decisoes.csv` | Apresentar o CSV e o registro como gancho com a Plataforma Digital AMS da Cruz Vermelha | +1 pt |
| 4. Pouca visibilidade de operação | `logging` simples; custo e tokens gravados, mas não mostrados | Expor custo e duração por execução no rastro ou no `/saude` | Pequeno; o João Lisboa olha custo |

### Ideia: 8 de 10

A faixa 9–10 é "novo e óbvio depois que você vê". A ideia tem isso, mas é contada pelo lado errado:

1. **Parece um classificador de risco.** "Propor o nível de risco da unidade" soa como "IA que lê tiroteios e dá nota": perto de segurança pública e do que a Plataforma AMS já faz.
2. **A parte nova está escondida.** O que ninguém faz é o paciente não perder o atendimento: remarcação, outra clínica, resposta pelo link, ligação para quem não respondeu. Está no código (`/r/{token}`, fase R), mas aparece no README só no fim.
3. **Falta validação humana.** Sem gerente ou ACS real dizendo "isso resolveria meu dia", a ideia fica como hipótese.

Como chegar ao 9: abrir com **"quando uma clínica fecha por tiroteio, nenhum paciente fica sem atendimento"**. O nível de risco vira o meio, e o cuidado com o paciente vira o produto.

## O que os vencedores tinham

- Já têm: agente que orquestra e age; determinismo onde importa (regra-guarda, GTFS, rota) e modelo onde há julgamento; freios e humano na decisão grave; dados abertos (CNES, GTFS da SMTR, Fogo Cruzado); planejamento versionado em `docs/`.
- Faltam: estar no ar; passos do agente visíveis na tela; uma pessoa real com nome; um momento de valor claro na demo; plano B gravado.

## Plano até 17h30 (a partir das 14h37; congelar às 16h30)

1. **Gerar o domínio público no Railway** (Settings → Networking → Generate Domain) e testar `/saude` e `POST /relatos` de fora. +12 pts e tira a desclassificação. ~10 min. Marcell.
2. **Tornar o repositório público** e conferir numa aba anônima. Tira a desclassificação. 2 min. Só a Clara (dona). Pode ser já: não há segredo no histórico.
3. **Front mínimo ligado à API real**, partindo do protótipo do PR #4 (já usa os formatos da seção 2.5): trocar o `DB` de exemplo por chamadas a `/painel`, `/relatos`, `/execucoes/{id}/stream`, `/decisoes/{id}/aprovar` e `/avisos`, e tirar os rótulos "ao vivo" falsos. +7 a 9 pts em Produto e +2 a 3 em Fluxo agêntico. ~90 min. Plano B de 45 min: relato, passos ao vivo e aprovar.
4. **README completo:** time, trilha, problema, solução, link, exemplo em 3 passos, como usaram a IA (apontando `docs/`) e limites. +2 a 4 pts. ~20 min.
5. **Gerente real com nome:** uma ligação e uma frase no README e no pitch. +4 a 6 pts em Impacto. ~20 min.
6. **Vídeo de reserva** gravado no deploy entre 16h15 e 16h30. +1 a 2 pts.
7. **Agente de voz (ElevenLabs): só se os itens 1 a 5 estiverem prontos até 15h45.** Senão, fica como próximo passo e entra no vídeo.

Atenção: o REGRAS congela o código às 17h00, e commit depois das 17h30 desclassifica, inclusive o do agente de código.

## Banca

### Roteiro de 6 min

- **0:00–0:45:** "784 vezes este ano, uma unidade de saúde do Rio parou por tiroteio. Às 6h, a gerente decide sozinha." Mais a frase do gerente real, se houver.
- **0:45–4:00:** demo ao vivo. Um jurado digita o relato; o agente escolhe as ferramentas (outro relato gera outra trilha); propõe alto; a gerente aprova; a fase B remarca; o paciente responde pelo `/r/`. Momento "uau": a ligação ou o `conferir_resultado` pegando um erro.
- **4:00–5:00:** um slide de arquitetura, o diagrama "Como o agente trabalha": gatilhos, fases A e B, Volta, freios.
- **5:00–6:00:** placar de 24/01 (regra × agente) e o caminho de adoção: CPSI e o desafio de saúde de dezembro.

Por jurado: para o João Lisboa, qual decisão é do agente e onde o humano aprova; para o Luca Cosivi, repositório limpo, histórico honesto e time que continua; para a Prefeitura, dados oficiais (CNES, GTFS da SMTR) e CPSI.

### Perguntas prováveis

1. **"Como vocês usaram IA para construir?"** Claude Code para escrever o código, com as regras e os planos versionados em `docs/`. As decisões de produto foram do time.
2. **"O que o agente decide que um if/else não decidiria?"** Ler relato ambíguo, pesar fontes que se contradizem, propor nível diferente da regra com justificativa, escolher a clínica de cada paciente e quando reavaliar. A regra é a segunda opinião.
3. **"E se o agente errar para baixo?"** Nível abaixo da regra sempre espera o gerente (freio D3+). Se o agente falhar, vale o nível da regra, em revisão manual.
4. **"Por que modelos chineses no OpenRouter na fase B?"** Custo. Os dados de paciente são sintéticos; em produção, a fase B iria para um provedor com acordo de dados (LGPD). Combinar com a Milena.
5. **"Quanto custa e escala?"** Teto de US$ 5 por dia, 40 execuções por hora, 10 por IP. A regra, barata, roda para todas as unidades; o agente só entra onde há sinal.
6. **"Funciona com 100× usuários?"** Hoje é instância única de propósito (SQLite e agendador no processo). Em produção: fila para as execuções, Postgres e agendador separado.

### Plano B

Vídeo gravado no deploy, dados de 24/01 já carregados para a Validação e, se o Wi-Fi cair, o vídeo, sem hotspot, como pediu o evento.
