# Central Integrada de Gestão Comercial e Produção Gráfica

Sistema web interno (LAN, custo zero) que evolui a Central pessoal existente:
agenda/tarefas preservadas + clientes, catálogo/custos/regras de preço, orçamentos,
pedidos com trava de sinal, produção, arquivos com fila manual e **triagem de
arquivos do WhatsApp (MEGACÓPIAS)**, caixa, recebimentos recorrentes, campanhas e
atendimento assistido (WhatsApp manual).

> **Estado:** protótipo funcional. Na máquina da empresa o banco foi iniciado
> **limpo, sem `seed_ficticio`** (começo com dados reais); dados fictícios
> (`fixtures_ficticios/`) servem apenas para testes/demonstração.
>
> **Guia da equipe:** `Guia_Utilizacao_CentralGrafica_Casa_das_Copias.pdf`
> (passo a passo de utilização; arquivo local da empresa, não versionado aqui).

## Stack
Python 3.12 · Django 5.2 LTS · SQLite (dev) / PostgreSQL via `.env` · templates Django + CSS próprio (visual escuro inspirado na Central) · pytest · ruff · OCR local opcional (Tesseract pt-BR, via `pytesseract`).
Sem serviços pagos por padrão, sem APIs pagas, sem exposição à internet.

## Instalação (Windows)
**Máquina nova/empresa:** ver [`docs/INSTALACAO_EMPRESA.md`](docs/INSTALACAO_EMPRESA.md) —
`scripts\INSTALAR.bat` prepara venv/deps/.env/migrate/collectstatic;
`scripts\criar_banco_postgres.ps1` cria o banco Postgres; `scripts\INSTALAR_SERVICO.bat` (Admin)
instala o serviço automático + firewall LAN.
Pré-requisitos: Python 3.12 64-bit ("Add Python to PATH") e Git.
```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
copy .env.example .env   # ajuste DJANGO_ALLOWED_HOSTS/CSRF com o IP do PC na LAN
.\.venv\Scripts\python.exe manage.py migrate
.\.venv\Scripts\python.exe manage.py runserver 0.0.0.0:8000
```
Ou simplesmente `scripts\INICIAR.bat`. Acesse `http://IP-DO-PC:8000` nos computadores
da equipe (iPhone inclusive, mesmo Wi-Fi) e selecione um **perfil** em `/perfil/`.

> Rode o projeto **fora de pastas sincronizadas** (OneDrive/Drive): caminhos locais
> (ex.: `C:\CentralGrafica\`) evitam lock de sincronização no `db.sqlite3` e arte de
> cliente na nuvem. O `seed_ficticio` é só para teste — não rode na máquina da empresa.

**Outro computador da empresa (clone limpo, sem dados fictícios):** siga
[`docs/CLONE_EMPRESA.md`](docs/CLONE_EMPRESA.md) — pressupõe Python 3.12 + Git,
instala OCR opcional e sobe com `criar_perfis` + `importar_catalogo_aprovado`
(perfis-papel e os 5 itens aprovados da planilha; o item pendente fica fora).
Material de consulta da equipe em [`docs/materiais/`](docs/materiais/).

### PostgreSQL (produção-alvo)
Instale o PostgreSQL 17, crie o banco `central_grafica` e no `.env` use
`DB_ENGINE=postgres` + `DB_USER/DB_PASSWORD/DB_HOST/DB_PORT`. Depois `migrate`.
Para 3–5 usuários simultâneos, prefira Postgres ao SQLite.

## Triagem de arquivos do WhatsApp (MEGACÓPIAS) e Monitor

Arquivos baixados pelo WhatsApp são classificados em **sugestão** (nunca aprovação
automática) e só arquivados fisicamente após aprovação humana na fila:

- **Categorias:** `COMPROVANTE_MEGACOPIAS` (Pix/transferência a favor da empresa,
  casando por nome **e CNPJ** configurados no `.env`), `IMPRESSAO`, `ARTE_PRONTA`,
  `REFERENCIA`, `LIXO` (comprovante/boleto alheio, print de conversa, documento
  pessoal) e `revisao_manual` (sem sinal suficiente).
- **Saída por arquivo:** cliente existente (nome exato do cadastro, sem acento na
  busca), `identificador_tema` (CamelCase, máx. 3 palavras), `detalhes_tecnicos`
  (hífen, ex.: `Colorido-A4`, `CartaoVisita`), confiança, motivo, sinais e nome
  sugerido de arquivamento. Texto integral de documentos pessoais **não** é gravado.
- **Ordem:** regras determinísticas locais primeiro (texto de PDF, OCR local,
  metadados, nome) · modelo via `opencode run --file` **só nos ambíguos** e somente
  com `TRIAGEM_USAR_MODELO=True` (timeout e JSON validados; qualquer falha cai em
  revisão, nunca em LIXO) · `_PRINT` sempre em conferência humana.
- **Fluxo:** `DOWNLOAD_DIR` (pasta de downloads do WhatsApp) → cópia ingerida em
  `INTAKE_DIR/uploads` com dedup SHA-256 (original intacto) → fila em `/arquivos/`
  → aprovação humana → cópia física em `ARQUIVOS_MEGACOPIAS_DIR`
  (`1_PRODUCAO/`, `Clientes/<cliente>/`, `2_FINANCEIRO_LIXO/Comprovantes_Megacopias/`,
  `2_FINANCEIRO_LIXO/Descartes/`, `3_REVISAO/`). LIXO é quarentena até um humano confirmar.
- **Monitor** (`/arquivos/monitor/`): contadores por estado, por categoria legada,
  por categoria final da triagem e `_PRINT` aguardando conferência.

```powershell
# Varredura manual/agendada da pasta de downloads (janela de estabilidade + lock)
.\.venv\Scripts\python.exe manage.py escanear_whatsapp [--fonte DIR] [--estavel-min N]
.\.venv\Scripts\python.exe manage.py escanear_entrada   # só a pasta de entrada (INTAKE_DIR)
```
Agendamento diário às 17h (com catch-up se o PC estiver desligado):
`scripts\INSTALAR_TRIAGEM.bat` (cria a tarefa — **não** roda a varredura na hora);
remover com `scripts\DESINSTALAR_TRIAGEM.bat`.
OCR de imagem: instale o Tesseract pt-BR e aponte `TESSERACT_BIN` no `.env`
(sem ele, comprovante em imagem cai em revisão manual).

Variáveis novas no `.env` (ver `.env.example`): `MEGACOPIAS_CNPJ`, `MEGACOPIAS_NOMES`,
`DOWNLOAD_DIR`, `TRIAGEM_USAR_MODELO`, `TRIAGEM_TIMEOUT_SEGUNDOS`, `OPENCODE_BIN`,
`TESSERACT_BIN`, `ARQUIVOS_MEGACOPIAS_DIR`.

## Decisões e limitações importantes
- **Autenticação = perfil sem senha** (decisão registrada): qualquer dispositivo da LAN
  pode escolher qualquer perfil; o AuditLog registra autoria declarada, **não é segurança**.
  Se a empresa mudar de ideia, troque para login real do Django (`AUTH_MODE`).
- **Alertas de 60 min:** por polling da API (`/api/alerts/due/` + banner no painel) a cada
  minuto com o navegador aberto. Notificações push exigem HTTPS/contexto seguro e não
  funcionam garantidas em HTTP na LAN nem com navegador fechado — validar agente
  Windows/Google Calendar na implantação (ver briefing §6).
- **IA:** `AI_PROVIDER=stub` (regras determinísticas: extração, rascunho, sugestão de
  categoria/serviço com motivo). Interface Ollama opcional desligada; **a IA nunca**
  calcula preço final, aprova, paga, libera produção, envia WhatsApp ou apaga dados.
  Na triagem, o modelo (quando ligado) só sugere categoria/cliente/tema em caso ambíguo —
  a decisão continua humana na fila.
- **Preço:** `preço = custo × (1 + acréscimo)` ou por margem `custo ÷ (1 − margem)`,
  sempre exibindo custo, regra, preço sugerido, lucro e margem. **Acréscimo de 100% ≠
  margem de 100%.** Sem custo/regra aprovada → `pendente_revisao` (nada inventado).
- **Pedido:** produção só libera com aprovação registrada + sinal confirmado por usuário,
  ou exceção de perfil administrador/produção com justificativa (auditada).
- **Arquivos:** pasta dedicada `INTAKE_DIR` (e ingestão copiada dos downloads do
  WhatsApp), anti-execução, limite de tamanho, SHA-256/deduplicação, tipo real por
  magic number, fila manual para o incerto, original nunca sobrescrito. Pré-impressão é
  **alerta**, não aprovação automática (PDF: MediaBox/fontes; imagem: dimensões/DPI/modo via Pillow).
- **Planilhas:** importação CSV com prévia/relatório e deduplicação idempotente
  (caixa: `data,cliente,telefone,servico,valor`; estamparia:
  `data,cliente,produto,quantidade,status_envio`). Google Sheets/Drive: nesta versão,
  backup manual do ZIP gerado para a pasta do Drive (criptografar antes).
- **Central pessoal (Artifact):** importar exportação JSON com
  `python manage.py importar_central_legada exportacao.json` (formato documentado no
  comando). O banco privado do Artifact **não** é acessado diretamente.
- **Backup/restauração:** `scripts\BACKUP.bat` (ou `manage.py backup_local`) gera ZIP em
  `backups/` com dump do banco + arquivos gerenciados. Restaurar: `migrate` +
  `loaddata banco.json` do ZIP. Teste a restauração antes de usar dados reais.
  Não sincronize o `db.sqlite3` ativo como documento comum.

## Operação na empresa (checklist)
IP reservado no roteador (DHCP reservation) · sem suspensão automática de energia ·
Firewall do Windows liberando só a rede privada na porta 8000 · **nunca** abrir porta
no roteador · nobreak recomendado · Windows 10 fora de suporte (avaliar atualização
antes de dados reais) · projeto fora de pastas sincronizadas (OneDrive/Drive).

## Testes
```powershell
scripts\TESTAR.bat        # pytest + manage.py check
.\.venv\Scripts\python.exe -m ruff check apps config tests
```
Suíte atual: **74 testes** — incluindo `tests/test_triagem.py` (matriz de cenários
sintéticos por tipo de arquivo, falhas do modelo mockado, cliente/tema/detalhes) e
`tests/test_triagem_stress.py` (200 arquivos idempotentes, tempestade de timeout,
arquivo >25 MB, colisões de nome). Cobertura medida no módulo de triagem: ~87%.

## Estrutura
`apps/core` (pricing/workflow/arquivos/IA stub/auditoria/perfis) · `apps/agenda`
(evolução de itens/recebimentos) · `apps/comercial` (clientes/catálogo/orçamentos/
pedidos/campanhas/atendimento) · `apps/financeiro` (caixa) · `apps/producao` (fila) ·
`apps/arquivos` (entrada/importações + `triagem.py`/Monitor) · `config/` ·
`templates/` · `scripts/` · `tests/`.
