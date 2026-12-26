# ADR 0001 — Arquitetura e transição da Central pessoal

Data: 2026-12-26 · Status: aceito no escopo do protótipo

## Contexto
Fontes analisadas: `briefing_unificado` (PDF), `conversa_preparacao_opencode` (PDF),
`CentralNicolas.md` (código do Artifact), 2 txts Duck.ai, protótipo fictício (zip) e 2 áudios OGG (transcritos com Whisper local).

Contradições entre fontes resolvidas com o usuário: autenticação (perfil sem senha),
banco (SQLite dev + Postgres configurável), local (pasta atual) e IA (stub determinístico).

## Decisão
- **Novo sistema Django local substitui o Artifact como fonte principal após homologação**;
  a Central pessoal é preservada conceitualmente (tipos `compromisso/tarefa/reuniao/captacao`,
  campo `quem`, áreas configuráveis, recebimentos por mês) e seus dados entram por
  **importador idempotente de exportação JSON** — sem acesso ao banco privado do Artifact
  (capacidades `db/sample/dictation/ui` são da plataforma original e não foram copiadas).
- Núcleo do protótipo fictício preservado: `calcular_preco`, `validar_transicao`,
  `validar_arquivo_entrada` (mesmas assinaturas/testes), endurecido com validações adicionais.
- PostgreSQL é o alvo de produção; SQLite apenas para desenvolvimento/teste rápido.
- Alertas por polling (HTTP LAN não garante push); IA local Ollama apenas como interface
  opcional desligada (`AI_PROVIDER=stub`).

## Consequências / pendências antes de dados reais
Exportação real da Central; planilhas reais (mapear abas além das amostras); tabela de
custos de fornecedores com datas/fontes; percentuais aprovados (refugo/taxas/tributos —
contabilista); regra de sinal por tipo de pedido; pasta de entrada e pasta do Drive;
teste de alerta em todas as estações; teste de restauração de backup; avaliar login real
e troca do Windows 10 (fim de suporte). Nada disso foi inventado.
