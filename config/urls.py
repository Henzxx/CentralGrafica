from django.contrib import admin
from django.urls import path

from apps.agenda import views as agenda_views
from apps.arquivos import views as arquivos_views
from apps.comercial import views as comercial_views
from apps.core import views as core_views
from apps.financeiro import views as financeiro_views
from apps.producao import views as producao_views

urlpatterns = [
    path("admin/", admin.site.urls),
    path("", core_views.dashboard, name="dashboard"),
    path("perfil/", core_views.perfil_selecionar, name="perfil"),
    path("agente/prever/", core_views.agente_prever, name="agente_prever"),
    path("agente/criar/", core_views.agente_criar, name="agente_criar"),
    path("health/", core_views.healthcheck, name="healthcheck"),
    # Agenda (evolucao da Central pessoal)
    path("agenda/", agenda_views.agenda, name="agenda"),
    path("agenda/item/novo/", agenda_views.item_criar, name="item_criar"),
    path("agenda/item/<int:pk>/alternar/", agenda_views.item_toggle, name="item_toggle"),
    path("agenda/recebimentos/", agenda_views.recebimentos, name="recebimentos"),
    path("agenda/recebimentos/novo/", agenda_views.recebimento_criar, name="recebimento_criar"),
    path("agenda/recebimentos/<int:pk>/marcar/", agenda_views.recebimento_marcar, name="recebimento_marcar"),
    # Comercial
    path("clientes/", comercial_views.cliente_lista, name="clientes"),
    path("clientes/novo/", comercial_views.cliente_criar, name="cliente_criar"),
    path("clientes/<int:pk>/", comercial_views.cliente_detalhe, name="cliente_detalhe"),
    path("catalogo/", comercial_views.catalogo, name="catalogo"),
    path("catalogo/produto/novo/", comercial_views.produto_criar, name="produto_criar"),
    path("catalogo/material/novo/", comercial_views.material_criar, name="material_criar"),
    path("catalogo/fornecedor/novo/", comercial_views.fornecedor_criar, name="fornecedor_criar"),
    path("catalogo/regra/nova/", comercial_views.regra_criar, name="regra_criar"),
    path("orcamentos/", comercial_views.orcamento_lista, name="orcamentos"),
    path("orcamentos/novo/", comercial_views.orcamento_criar, name="orcamento_criar"),
    path("orcamentos/<int:pk>/", comercial_views.orcamento_detalhe, name="orcamento_detalhe"),
    path("orcamentos/<int:pk>/item/", comercial_views.orcamento_item_criar, name="orcamento_item_criar"),
    path("orcamentos/<int:pk>/aprovar/", comercial_views.orcamento_aprovar, name="orcamento_aprovar"),
    path("pedidos/", comercial_views.pedido_lista, name="pedidos"),
    path("pedidos/novo/", comercial_views.pedido_criar, name="pedido_criar"),
    path("pedidos/<int:pk>/", comercial_views.pedido_detalhe, name="pedido_detalhe"),
    path("pedidos/<int:pk>/transicao/", comercial_views.pedido_transicao, name="pedido_transicao"),
    path("pedidos/<int:pk>/sinal/", comercial_views.pedido_sinal, name="pedido_sinal"),
    path("atendimento/", comercial_views.atendimento, name="atendimento"),
    path("campanhas/", comercial_views.campanha_lista, name="campanhas"),
    path("campanhas/nova/", comercial_views.campanha_criar, name="campanha_criar"),
    # Financeiro
    path("caixa/", financeiro_views.caixa, name="caixa"),
    path("caixa/lancar/", financeiro_views.lancar, name="caixa_lancar"),
    # Producao
    path("producao/", producao_views.quadro, name="quadro_producao"),
    path("producao/<int:pk>/acao/", producao_views.tarefa_acao, name="producao_acao"),
    # Arquivos e importacao
    path("arquivos/", arquivos_views.arquivos_lista, name="arquivos"),
    path("arquivos/monitor/", arquivos_views.monitor, name="monitor_arquivos"),
    path("arquivos/upload/", arquivos_views.arquivo_upload, name="arquivo_upload"),
    path("arquivos/escanear/", arquivos_views.escanear_pasta, name="escanear_pasta"),
    path("arquivos/escanear-downloads/", arquivos_views.escanear_downloads, name="escanear_downloads"),
    path("arquivos/<int:pk>/classificar/", arquivos_views.arquivo_classificar, name="arquivo_classificar"),
    path("arquivos/<int:pk>/baixar/", arquivos_views.arquivo_baixar, name="arquivo_baixar"),
    path("arquivos/importar/", arquivos_views.importar, name="importar"),
    # APIs (compatibilidade com o prototipo)
    path("api/pricing-preview/", core_views.pricing_preview, name="pricing_preview"),
    path("api/orders/<int:order_id>/transition/", core_views.transition_order, name="transition_order"),
    path("api/alerts/due/", core_views.due_alerts, name="due_alerts"),
    path("api/imports/sample/", core_views.import_sample_sheets, name="import_sample_sheets"),
    path("api/ai/draft/", core_views.ai_draft_response, name="ai_draft_response"),
]
