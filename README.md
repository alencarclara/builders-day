# Copiloto do Programa Acesso

**Deploy:** https://www.lepv.online

▶ **Vídeo de demonstração:** [assistir](https://github.com/alencarclara/builders-day/raw/main/docs/video-demo.mp4) ([arquivo](docs/video-demo.mp4))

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

## O que veio pronto
Só bibliotecas, serviços e dados públicos de terceiros (Fogo Cruzado, CNES, GTFS da SMTR, OpenStreetMap); código, prompts e dados tratados são do evento. Pacientes e agenda são fictícios. Lista completa: [`docs/TERCEIROS.md`](docs/TERCEIROS.md).

## Limites

- A ligação ao paciente é simulada no navegador (`/ligacao`), com voz sintetizada. A ligação telefônica real pelo Twilio está pronta no código, sem chaves no deploy.
- Pacientes e agenda são fictícios. Os avisos ficam na caixa de saída; o e-mail só sai para o endereço que a pessoa que está testando informa.
- O acerto do agente foi medido contra um único dia (24/01/2025), com gabarito tirado da imprensa.
- Os limites da regra-guarda e do encaminhamento (distâncias, janelas, tempo de viagem para gestante) são proposta do time, para a SMS calibrar.
