# Central Integrada de Gestão Comercial e Produção Gráfica

Sistema web interno (LAN, custo zero) que evolui a Central pessoal existente:
agenda/tarefas preservadas + clientes, catálogo/custos/regras de preço, orçamentos,
pedidos com trava de sinal, produção, arquivos com fila manual, caixa, recebimentos
recorrentes, campanhas e atendimento assistido (WhatsApp manual).

> **Estado:** protótipo funcional com **dados fictícios** (`fixtures_ficticios/`).
> Não foi feita migração de dados reais (nenhuma exportação real foi fornecida).

## Stack
Python 3.12 · Django 5.2 LTS · SQLite (dev) / PostgreSQL via `.env` · templates Django + CSS próprio (visual escuro inspirado na Central) · pytest · ruff.
Sem serviços pagos, sem APIs pagas, sem exposição à internet.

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
.\.venv\Scripts\python.exe manage.py seed_ficticio   # dados FICTÍCIOS de demonstração
.\.venv\Scripts\python.exe manage.py runserver 0.0.0.0:8000
```
Ou simplesmente `scripts\INICIAR.bat`. Acesse `http://IP-DO-PC:8000` nos computadores
da equipe (iPhone inclusive, mesmo Wi-Fi) e selecione um **perfil** em `/perfil/`.

### PostgreSQL (produção-alvo)
Instale o PostgreSQL 17, crie o banco `central_grafica` e no `.env` use
`DB_ENGINE=postgres` + `DB_USER/DB_PASSWORD/DB_HOST/DB_PORT`. Depois `migrate`.
Para 3–5 usuários simultâneos, prefira Postgres ao SQLite.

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
- **Preço:** `preço = custo × (1 + acréscimo)` ou por margem `custo ÷ (1 − margem)`,
  sempre exibindo custo, regra, preço sugerido, lucro e margem. **Acréscimo de 100% ≠
  margem de 100%.** Sem custo/regra aprovada → `pendente_revisao` (nada inventado).
- **Pedido:** produção só libera com aprovação registrada + sinal confirmado por usuário,
  ou exceção de perfil administrador/produção com justificativa (auditada).
- **Arquivos:** pasta dedicada `INTAKE_DIR` (não Downloads), anti-execução, limite de
  tamanho, SHA-256/deduplicação, tipo real por magic number, fila manual para o incerto,
  original nunca sobrescrito. Pré-impressão é **alerta**, não aprovação automática
  (PDF: MediaBox/fontes; imagem: dimensões/DPI/modo via Pillow).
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
antes de dados reais).

## Testes
```powershell
scripts\TESTAR.bat        # pytest + manage.py check
.\.venv\Scripts\python.exe -m ruff check apps config tests
```
## Estrutura
`apps/core` (pricing/workflow/arquivos/IA stub/auditoria/perfis) · `apps/agenda`
(evolução de itens/recebimentos) · `apps/comercial` (clientes/catálogo/orçamentos/
pedidos/campanhas/atendimento) · `apps/financeiro` (caixa) · `apps/producao` (fila) ·
`apps/arquivos` (entrada/importações) · `config/` · `templates/` · `scripts/` · `tests/`.
