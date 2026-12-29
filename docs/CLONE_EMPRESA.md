# Subir o CentralGrafica em outro computador da empresa (clone limpo)

Do ZIP/baixar do GitHub até o sistema no ar — **sem dados fictícios**. Cerca de 15 min
mais os downloads. Pré-requisito: Windows com acesso à rede local da empresa.

## 1. Instalar as ferramentas (uma vez)

```powershell
winget install --id Python.Python.3.12 -e --accept-package-agreements --accept-source-agreements
winget install --id Git.Git -e --accept-package-agreements --accept-source-agreements
```

Feche e reabra o terminal. Confira: `py -3.12 --version` → `Python 3.12.x`.

## 2. Baixar o projeto (fora do OneDrive)

```powershell
git clone https://github.com/Henzxx/CentralGrafica.git C:\CentralGrafica\CentralGrafica-main
Set-Location C:\CentralGrafica\CentralGrafica-main
```

Sem Git? No site do repo: **Code → Download ZIP** e extraia em pasta local equivalente
(nunca dentro do OneDrive/Drive — sincronização trava o `db.sqlite3` e sobe arte de cliente).

## 3. Instalar dependências e gerar o `.env`

```powershell
powershell -ExecutionPolicy Bypass -File scripts\instalar.ps1
```

Isso cria `.venv`, instala `requirements.txt`, gera `.env` (detecta IP `192.168.*`),
roda `migrate` + `collectstatic`. Depois ajuste o `.env` deste PC:

- `DJANGO_ALLOWED_HOSTS` / `DJANGO_CSRF_TRUSTED_ORIGINS` com o IP **deste** computador na LAN;
- `DJANGO_SECRET_KEY` própria e, para uso real, `DJANGO_DEBUG=False`;
- `DOWNLOAD_DIR`: vazio = `%USERPROFILE%\Downloads` (automático) — só preencha se for outra pasta;
- `MEGACOPIAS_CNPJ` (só dígitos, sem pontuação) e `MEGACOPIAS_NOMES`;
- `TRIAGEM_USAR_MODELO`: só `True` se o OpenCode CLI estiver instalado neste PC
  (`OPENCODE_BIN` = caminho do `opencode.exe`); desligado, a triagem determinística
  continua e os ambíguos vão para revisão humana.

## 4. Perfis e catálogo aprovado (sem dados fictícios)

```powershell
.\.venv\Scripts\python.exe manage.py criar_perfis            # 4 perfis-papel
.\.venv\Scripts\python.exe manage.py importar_catalogo_aprovado  # 5 produtos + regras aprovadas
```

Ambos idempotentes (rodar de novo não duplica). Sem o catálogo, todo orçamento
nasce `pendente_revisao`. Clientes reais são cadastrados em `/clientes/` — o
`seed_ficticio` **não** deve ser usado nesta máquina.

## 5. OCR opcional (comprovante em imagem)

```powershell
powershell -ExecutionPolicy Bypass -File scripts\instalar_ocr.ps1
```

Instala o Tesseract, baixa o idioma `por` e grava `TESSERACT_BIN` no `.env`.
Sem OCR, comprovante em print/imagem cai em revisão manual.

## 6. Subir e liberar na rede

```powershell
scripts\INICIAR.bat          # desenvolvimento: http://IP-DESTE-PC:8000
```

- Reserve o IP deste PC no roteador; rede do Windows em **Privada**; nunca abra porta no roteador.
- Serviço automático no boot + firewall da LAN (como Administrador): `scripts\INSTALAR_SERVICO.bat`.
- Triagem diária do WhatsApp às 17h: `scripts\INSTALAR_TRIAGEM.bat` (com catch-up).
- Primeiro acesso da equipe: `http://IP-DO-PC:8000/perfil/` — cada um seleciona o seu perfil.

## 7. Conferir

```powershell
scripts\TESTAR.bat           # pytest + check (clone limpo: tudo verde)
curl http://127.0.0.1:8000/health/
```

Material de consulta para a equipe: [`materiais/`](materiais/) (PDF-guia de utilização,
planilha de catálogo/custos e modelos CSV de exemplo).
