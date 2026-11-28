# Copiloto do Programa Acesso

**Deploy:** https://www.lepv.online

▶ **Vídeo de demonstração:** [assistir (60 s)](docs/video-demo.mp4)

**Time:** LEPV · **Trilha:** Aberta · **Integrantes:** Clara Alencar, Fellipe Vieira, Marcell Parra e Milena Gallotte

## Problema
**Quem:** o gerente de Clínica da Família em território com tiroteio. Ouvimos duas pessoas que viveram isso:
- **Lucas Rodrigues**, ex-acadêmico de medicina na Clínica da Família Zilda Arns, no Complexo do Alemão: a informação muitas vezes chegava ao gerente pelos traficantes; os funcionários avisavam sobre o território num grupo de WhatsApp; o paciente era avisado por WhatsApp, quando dava.
- **Mauricio Tostes**, gerente de obras da Secretaria de Habitação: com tiroteio, a decisão de fechar a clínica pode levar mais de uma hora.

**Custo:** mais de uma hora de equipe e pacientes expostos até a decisão, e paciente que só descobre na porta que a unidade fechou.

## Solução
Um agente lê os tiroteios do Fogo Cruzado ao vivo e os relatos da equipe, propõe o nível de risco com a evidência usada e, com a decisão aprovada, remarca, encaminha e avisa os pacientes afetados.

## Arquitetura
- **Agente avaliador** (Claude Opus 5.5): consulta tiroteios, unidades e relatos, confere a regra e registra a decisão justificada.
- **Agente de cuidado** (GLM 5.3): agenda, unidades abertas, rota de ônibus, remarcação, avisos e ligação ao paciente; confere o próprio resultado.
- **Decisão humana:** fechar, reabrir ou contrariar a regra só vale com a aprovação do gerente; tudo fica na trilha e em `decisoes.csv`.
- **IA na construção:** código escrito com Claude Code; o time definiu regras e freios e revisou com cerca de 320 testes automáticos.

FastAPI, SQLite, React, Docker, Railway. Detalhes em [`docs/`](docs/).

## Como testar (sem login)
1. Abra https://www.lepv.online. A primeira página apresenta o problema e a solução; o produto fica em **Sala do gerente**.
2. Escolha uma clínica em "Gerente de" e envie o relato: "Ouvimos tiros na rua de trás agora."
3. Veja a trilha na aba "Agente" e aprove a proposta em "Decisões"; os avisos e o link do paciente aparecem em seguida.
4. O agente leva de 1 a 2 minutos para investigar; os passos aparecem ao vivo na aba "Agente".

**Sem tiroteio agora?** Abra **Validação** e clique em **Simular**: o sistema volta à manhã de 24/01/2025, com os tiroteios reais do Fogo Cruzado daquele dia e relógio simulado, e você faz o papel do gerente na Sala. O agente roda de verdade; a tela avisa que é simulação.

## O que veio pronto
Só bibliotecas, serviços e dados públicos de terceiros (Fogo Cruzado, CNES, GTFS da SMTR, OpenStreetMap); código, prompts e dados tratados são do evento. Pacientes e agenda são fictícios. Lista completa: [`docs/TERCEIROS.md`](docs/TERCEIROS.md).
