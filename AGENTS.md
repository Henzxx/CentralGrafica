# AGENTS.md - Central Integrada de Gestao Comercial e Producao Grafica

## Regras Inegociaveis
- Idioma: Portugues (pt-BR).
- Custo zero: proibido usar APIs pagas, assinaturas ou WhatsApp Cloud API paga.
- Rede: apenas LAN privada; nunca expor porta no roteador.
- Human-in-the-loop: IA NUNCA calcula preco final, NUNCA aprova orcamento, NUNCA confirma pagamento, NUNCA libera producao, NUNCA envia WhatsApp automaticamente e NUNCA apaga dados.
- Integridade: valores em Decimal, exclusao logica, AuditLog em acoes criticas, nunca sobrescrever original de cliente, nunca executar arquivos recebidos.
- Resiliencia: funcoes essenciais funcionam sem IA local, sem Google Sheets/Drive e sem internet.
- Autenticacao: modo `profiles` = selecao de perfil SEM senha (decisao do usuario). Nao e autenticacao; autoria depende de honestidade na selecao. Nao tratar como seguro fora da LAN.
- Dados atuais: prototipo com dados ficticios em fixtures_ficticios/. Nunca usar dados reais de clientes para enviar a modelos online.
- Antes de alteracoes estruturais no banco: backup (`scripts\BACKUP.bat`) e testes (`scripts\TESTAR.bat`).
