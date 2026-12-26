# DESIGN.md — Sistema visual da Central Gráfica

Dashboard operacional interno (LAN), tema escuro de alto contraste.
Gerado com base em UI UX Pro Max (`ui-ux-pro-max`, `.opencode/skills/`) e
TypeUI Fundamentals (`.agents/skills/typeui-fundamentals/`).

## Paleta (tokens em `static/css/central.css`)

| Token | Valor | Uso |
|---|---|---|
| `--bg` | `#000` | fundo da página |
| `--s1` / `--s2` | `#0a0a0a` / `#121212` | superfícies/cards |
| `--ln` | `rgba(255,255,255,.1)` | bordas sutis |
| `--tx` / `--mut` | `#fff` / `rgba(255,255,255,.55)` | texto principal / secundário |
| `--red` (marca/ação) | `#ff1f3d` | botão primário `.btn`, marca |
| `--ok` | `#2fbf71` | aprovado, pronto, entregue, entradas |
| `--warn` | `#f5b82e` | em andamento, aguardando aprovação/sinal |
| `--info` | `#4f9cf9` | novo, rascunho, fila de conferência |
| `--bad-bg`/`--ok-bg`/`--warn-bg`/`--info-bg` | cor a 12% | fundo suave dos badges |

## Regras de reconhecimento (badges e cards)

- **Verde (`st-ok` / `k-ok`)**: concluído ou aprovado — `aprovado`, `pronto`, `entregue`, entradas no mês.
- **Âmbar (`st-warn` / `k-warn`)**: em andamento ou atenção — `aguardando_aprovacao`, `aguardando_sinal`, `liberado_producao`, `em_producao`.
- **Vermelho (`st-bad` / `k-bad`)**: urgente — cancelado, atrasado (badge extra `atrasado` + prazo em vermelho).
- **Azul (`st-info` / `k-info`)**: novo/fila — `rascunho`, `aguardando_orcamento`, arquivos para conferência.
- Badge = ícone/texto + cor de texto + borda e fundo suaves (nunca só cor: sempre o rótulo junto).
- Cards KPI urgentes só ganham o topo colorido (`k-*`) quando o valor é maior que zero.

## Tipografia e números

- Fonte do sistema (`system-ui`), sem fontes externas (custo zero/offline).
- Valores, prazos e preços sempre com `font-variant-numeric: tabular-nums`
  (classes `.num` e `.card b`) para colunas alinhadas.
- KPIs principais (`.cards-hero .card b`): 36px, peso 600. Secundários: 26px.

## Hierarquia e espaçamento

- Camadas: KPIs hero (pendências) → KPIs secundários → tabelas/listas.
- Cards com borda sutil + elevação leve (`box-shadow`), raio 16px.
- Seções `h2.sec` com respiro de 30px acima; grade com `gap` consistente (10–14px).
- Ação primária de cada tela em `.btn` (vermelho da marca); secundárias em `.btn.secundario`.

## Widget flutuante do agente

- Botão fixo no canto inferior direito (56px), acima de todo o conteúdo (`z-index: 50`),
  ícone SVG de assistente, `aria-label`/`title` "Falar com o Agente".
- Popover ancorado acima do botão (largura máx. 380px, responsivo), fecha com **X** ou **Esc**
  e volta o foco ao botão. Pulsação âmbar = ouvindo (voz), vermelha = processando/envio.
- Nunca cobre o cabeçalho/KPIs quando recolhido.
