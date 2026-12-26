# Instalação no computador da empresa (do zero)

Guia para reproduzir o ambiente em outro Windows, com o OpenCode instalado.
Repositório: https://github.com/Henzxx/CentralGrafica (privado)

## 0. Pré-requisitos (instalar uma vez)
```powershell
winget install --id Python.Python.3.12 -e --accept-package-agreements --accept-source-agreements
winget install --id Git.Git -e --accept-package-agreements --accept-source-agreements
winget install --id PostgreSQL.PostgreSQL.17 -e --accept-package-agreements --accept-source-agreements
```
- Feche e reabra o terminal após instalar (PATH). Verifique: `py -3.12 --version`, `git --version`.
- Na instalação do PostgreSQL, anote a senha do usuário `postgres`.
- Opcional: GitHub Desktop. O OpenCode será instalado por você; abra a pasta do projeto nele.

## 1. Baixar o projeto
```powershell
git clone https://github.com/Henzxx/CentralGrafica.git C:\Projetos\CentralGrafica
Set-Location C:\Projetos\CentralGrafica
```
(ou abra a pasta no OpenCode e peça ao agente de lá para executar a seção 2).

## 2. Instalação automática
```powershell
powershell -ExecutionPolicy Bypass -File scripts\instalar.ps1
```
O que faz: cria `.venv`, instala `requirements.txt`, gera `.env` com o IPv4 da LAN
detectado, roda `migrate` + `collectstatic` + `check`. Idempotente.
- Sem PostgreSQL configurado, usa SQLite (`DB_ENGINE=sqlite`) — bom para validar.
- Para dados fictícios de exemplo: `scripts\instalar.ps1 -ComSeed`.

## 3. Banco PostgreSQL (recomendado para uso real)
```powershell
powershell -ExecutionPolicy Bypass -File scripts\criar_banco_postgres.ps1
```
Pede a senha do `postgres` de forma segura, cria usuário `central_app` (senha gerada
só no `.env`) e banco `central_grafica`, ajusta o `.env` e migra.

## 4. Serviço automático (subir no boot)
Como Administrador:
```powershell
scripts\INSTALAR_SERVICO.bat
```
Cria o serviço Windows `CentralGraficaLocal` (NSSM em `scripts\tools\`, Waitress na
porta 8000, start automático) e a regra de firewall **somente sub-rede local**/perfil
privado. Remover: `scripts\DESINSTALAR_SERVICO.bat`.
Sem serviço, para desenvolvimento: `.venv\Scripts\python.exe manage.py runserver 0.0.0.0:8000`.

## 5. Rede local (importante)
- Reserve um IP fixo/DHCP reservation para o PC no roteador; se o IP mudar, ajuste
  no `.env`: `DJANGO_ALLOWED_HOSTS` e `DJANGO_CSRF_TRUSTED_ORIGINS`.
- Firewall: a regra do passo 4 já libera só a LAN. **Nunca** abra porta no roteador.
- Desative a suspensão automática de energia do PC; nobreak recomendado.
- Acesso da equipe: `http://IP-DO-PC:8000` no navegador (celular inclusive, mesmo Wi-Fi).
  Primeiro acesso: `/perfil/` — digite nome/papel (perfil sem senha, ver limitações no README).

## 6. Validação
```powershell
scripts\TESTAR.bat                                   # pytest (17 testes) + checks
.\.venv\Scripts\python.exe manage.py shell -c "from django.db import connection; print(connection.vendor)"
curl http://127.0.0.1:8000/health/
```
Esperado: testes verdes, vendor `postgresql` (se configurou o passo 3), health 200.

## 7. Prompt sugerido para o OpenCode na empresa
> Leia `README.md`, `AGENTS.md` e este guia. Execute a instalação (seções 2–4),
> rode os testes e suba o serviço. Não invente custos/regras comerciais.
> Qualquer dado real só entra após backup (`scripts\BACKUP.bat`) e aprovação.

## 8. Atualizações futuras
```powershell
git pull
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe manage.py migrate
.\.venv\Scripts\python.exe manage.py collectstatic --noinput
scripts\tools\nssm.exe restart CentralGraficaLocal
```
Backup: `scripts\BACKUP.bat` (ZIP verificado em `backups/`; copiar criptografado para
a pasta do Drive). Restaurar: `migrate` + `loaddata banco.json` do ZIP — testar antes de uso real.

## Observações
- Nada no código tem caminho/IP de máquina hardcoded (`.env` é por máquina, gitignored).
- Windows 10 está fora de suporte: avaliar Windows atualizado antes de dados reais.
- Autenticação atual é perfil sem senha (decisão registrada) — só LAN, sem exposição.
