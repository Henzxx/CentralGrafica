# ADR 0002 — Integração do Organizador Gráfica v3.2.0 à CentralGrafica

Data: 2026-12-26 · Status: implementado em branch `integracao-organizador` (revisar antes de merge)

## Decisão (estratégia híbrida, moldando o Organizador à Central)
1. **Pré-impressão completa portada**: `validar_prepress.py` (PyMuPDF) virou
   `apps.core.files_security.preflight_pdf` — sangria (3mm papelaria/5mm banners),
   CMYK/RGB, fontes não-curvas, DPI por tamanho, PDF/X, overprint, trapping e
   cobertura de tinta. Resultado continua **alerta, nunca aprovação automática**;
   sem PyMuPDF, cai para a checagem simples anterior (fallback gracioso).
2. **Nomenclatura como fonte de metadados**: parser `DD-MM_Cliente_Servico_Medida[_PRINT]`
   (`parsear_info_nome`) + gabaritos (`identificar_gabarito_asset`) + cliente de
   metadados CDR (ZIP/XML e OLE via `olefile` opcional) alimentam
   `FileAsset.cliente_legado`/`info_extraida`. `_PRINT` exige conferência humana
   na Central (nunca vai direto para impressão).
3. **Sidecars do Organizador são lidos** na ingestão (`.metadata/<arquivo>.meta.json`
   ao lado ou na raiz do fluxo): cliente/categoria/serviço/medida do sidecar têm
   precedência, com dedup por SHA-256 idempotente.
4. **Watcher substituído**: em vez do `watcher.ps1` (que vigiava Downloads e movia
   arquivos), a tarefa agendada `CentralGrafica_EscanearEntrada` roda
   `manage.py escanear_entrada` a cada 15 min sobre `INTAKE_DIR` (pasta dedicada,
   configurável — ex.: `C:\GRAFICA_FLUXO\01_HOJE_ENTRADA`), com trava exclusiva
   (lock msvcrt), janela de estabilidade (`INTAKE_JANELA_MINUTOS`, padrão 30) e
   arquivos incompletos (`.crdownload/.part/.download/.tmp`) ignorados.
   **Nada é movido ou impresso automaticamente.**
5. **GUI Tkinter aposentada**: status vira a página web `/arquivos/monitor/`.
6. **OCR opcional**: `pytesseract` + binário Tesseract só se presentes
   (`extrair_texto_imagem` retorna "" caso contrário); o `install.ps1` do
   Organizador (tarefa SYSTEM, atalhos, download do Tesseract) **não** é adotado —
   a instalação da empresa continua sendo a da Central (`docs/INSTALACAO_EMPRESA.md`),
   com `scripts\INSTALAR_WATCHER.bat` como passo adicional opcional.

## Consequências
- Dependências novas opcionais: `pymupdf`, `olefile`, `pytesseract` (todas com
  fallback gracioso; o sistema funciona sem nenhuma delas).
- PDFs mínimos de fixture (bytes sintéticos) caem no fallback — testes de
  pré-impressão usam PDFs gerados com PyMuPDF.
- `C:\GRAFICA_FLUXO\` pode ser usado como raiz física (`INTAKE_DIR` + `--recursivo`),
  mas as pastas `01_`–`99_` do Organizador **não** são criadas/movidas pela Central:
  a Central só registra metadados e aponta `caminho` para o arquivo onde ele está.

## Não portado de propósito
`watcher.ps1` (monitoramento de Downloads + movimentação automática), `monitor_gui.py`
(Tkinter), `migrar_legado.py` (migração em massa de acervo fica como ferramenta
separada do Organizador, fora da Central), `install.ps1`/`uninstall.ps1` do Organizador.
