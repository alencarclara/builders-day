# Copiloto do Programa Acesso

Projeto do Builders Day Rio (Trilha Aberta), entrega em 28/11/2026 às 17h30. Um agente ajuda o gerente de Clínica da Família a decidir o nível de risco da unidade quando há tiroteio por perto, cuida de quem dependia dela e avisa equipe e pacientes.

## Antes de qualquer mudança

1. Leia [docs/REGRAS.md](docs/REGRAS.md) inteiro. Ele traz os portões do hackathon que desclassificam, os freios do agente e as práticas do backend. Toda mudança de código, dado, prompt ou dependência segue essas regras.
2. Consulte [docs/PLANO.md](docs/PLANO.md) quando precisar de: decisões já tomadas (seção 0), ferramentas do agente (2.2), contrato da API (2.5), prioridades e horários (4), checklist de entrega (5).

## Comandos

- Subir: `docker compose up --build`
- Testar: `docker compose run --rm api pytest`
- Preparar dados: `docker compose run --rm api python scripts/preparar_dados.py`

## Ao terminar uma tarefa

Confira o critério "Pronto significa" (REGRAS, seção 6) e marque o item nos checklists do PLANO.
