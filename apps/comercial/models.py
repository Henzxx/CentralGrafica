from decimal import Decimal

from django.core.validators import MinValueValidator
from django.db import models

from apps.agenda.models import Client
from apps.core.pricing import calcular_preco, q2
from apps.core.workflow import LABELS as ORDER_LABELS


class Supplier(models.Model):
    nome = models.CharField("Fornecedor", max_length=160, unique=True)
    contato = models.CharField("Contato", max_length=160, blank=True)
    observacoes = models.TextField(blank=True)
    ativo = models.BooleanField(default=True)

    def __str__(self):
        return self.nome


class Material(models.Model):
    nome = models.CharField("Insumo/material", max_length=160)
    fornecedor = models.ForeignKey(Supplier, on_delete=models.SET_NULL, null=True, blank=True, related_name="materiais")
    unidade_compra = models.CharField("Unidade de compra", max_length=40, blank=True, help_text="Ex.: milheiro, rolo, unidade")
    unidade_consumo = models.CharField("Unidade de consumo", max_length=40, blank=True)
    custo = models.DecimalField("Custo", max_digits=12, decimal_places=4, default=Decimal(0),
                                validators=[MinValueValidator(Decimal(0))])
    data_referencia = models.DateField("Data de referência do custo", null=True, blank=True)
    fonte = models.CharField("Origem do custo", max_length=200, blank=True,
                             help_text="Ex.: tabela do fornecedor enviada em AAAA-MM-DD")

    def __str__(self):
        return self.nome


class Product(models.Model):
    nome = models.CharField("Nome", max_length=160)
    categoria = models.CharField("Categoria", max_length=80, blank=True,
                                 help_text="Ex.: canecas, banners, cartoes_visita, crachas, papeis, adesivos")
    descricao = models.TextField("Descrição", blank=True)
    etapas = models.CharField("Etapas de produção (separadas por vírgula)", max_length=400, blank=True,
                              help_text="Ex.: conferência de arte, impressão, acabamento, revisão")
    ativo = models.BooleanField("Ativo", default=True)

    class Meta:
        ordering = ["categoria", "nome"]

    def __str__(self):
        return self.nome

    @property
    def lista_etapas(self):
        padrao = ["conferencia", "producao", "acabamento", "revisao", "entrega"]
        etapas = [e.strip() for e in self.etapas.split(",") if e.strip()]
        return etapas or padrao


class PriceRule(models.Model):
    """Regra aprovada por humano. Nunca inventar percentuais: sem regra -> pendente_revisao."""

    TIPOS = [("acrescimo", "Acréscimo"), ("margem", "Margem sobre o preço")]
    produto = models.ForeignKey(Product, on_delete=models.CASCADE, null=True, blank=True, related_name="regras_preco")
    categoria = models.CharField("Categoria (se sem produto)", max_length=80, blank=True)
    tipo = models.CharField("Tipo", max_length=16, choices=TIPOS, default="acrescimo")
    percentual = models.DecimalField("Percentual (fração: 1.00 = 100%)", max_digits=8, decimal_places=4,
                                     help_text="1.00 = 100%. Acréscimo de 100% NÃO é margem de 100%.")
    refugo_pct = models.DecimalField("Refugo/perdas (fração)", max_digits=8, decimal_places=4, default=Decimal(0))
    taxas_pct = models.DecimalField("Taxas/tributos sobre o preço (fração)", max_digits=8, decimal_places=4,
                                    default=Decimal(0), help_text="Validar com a empresa/contador; não inventado pelo sistema")
    ativa = models.BooleanField(default=True)
    aprovado_por = models.CharField("Aprovado por", max_length=120, blank=True)
    vigencia_inicio = models.DateField(null=True, blank=True)
    vigencia_fim = models.DateField(null=True, blank=True)

    def __str__(self):
        alvo = str(self.produto) if self.produto_id else self.categoria
        return f"{alvo}: {self.tipo} {self.percentual}"

    @classmethod
    def vigente_para(cls, produto=None, categoria=""):
        qs = cls.objects.filter(ativa=True).order_by("-criado_em")
        if produto is not None and produto.pk:
            regra = qs.filter(produto=produto).first()
            if regra:
                return regra
        if categoria:
            return qs.filter(categoria=categoria).first()
        return None

    criado_em = models.DateTimeField(auto_now_add=True)


def _calcular_item(item) -> dict:
    """Aplica a regra vigente (produto > categoria). Sem custo/regra: pendente_revisao."""
    regra = PriceRule.vigente_para(item.produto, item.categoria)
    custo_insumo = Decimal(item.custo_unitario or 0) * Decimal(item.quantidade or 0)
    kwargs = {
        "custo_insumo": custo_insumo,
        "acabamento": Decimal(item.custo_acabamento or 0),
        "mao_de_obra": Decimal(item.custo_mao_de_obra or 0),
        "embalagem": Decimal(item.custo_embalagem or 0),
    }
    if regra:
        kwargs.update(refugo_pct=regra.refugo_pct, taxas_pct=regra.taxas_pct)
        if regra.tipo == "acrescimo":
            kwargs["acrescimo_pct"] = regra.percentual
        else:
            kwargs["margem_alvo_pct"] = regra.percentual
    return calcular_preco(**kwargs)


class Quote(models.Model):
    STATUS = [
        ("rascunho", "Rascunho"),
        ("pendente_revisao", "Pendente de revisão"),
        ("aguardando_aprovacao", "Aguardando aprovação do cliente"),
        ("aprovado", "Aprovado pelo cliente"),
        ("recusado", "Recusado"),
        ("expirado", "Expirado"),
    ]
    cliente = models.ForeignKey(Client, on_delete=models.PROTECT, related_name="quotes")
    versao = models.PositiveIntegerField("Versão", default=1)
    status = models.CharField("Status", max_length=24, choices=STATUS, default="rascunho")
    validade = models.DateField("Validade", null=True, blank=True)
    prazo_estimado = models.CharField("Prazo estimado", max_length=120, blank=True)
    observacoes = models.TextField(blank=True)
    aprovacao_data = models.DateTimeField("Aprovação registrada em", null=True, blank=True)
    aprovacao_canal = models.CharField("Canal da aprovação", max_length=80, blank=True)
    aprovacao_evidencia = models.TextField("Evidência/observação da aprovação", blank=True)
    criado_em = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-criado_em"]
        unique_together = [("cliente", "versao")]

    def __str__(self):
        return f"Orçamento #{self.pk} v{self.versao} — {self.cliente}"

    def recalcular(self):
        """Retorna dict com totais; marca pendente_revisao se qualquer item nao calculou."""
        total_custo = total_preco = Decimal(0)
        detalhes, pendente = [], False
        for item in self.itens.all():
            res = _calcular_item(item)
            item._calc = res
            detalhes.append(res)
            if res["status"] != "calculado":
                pendente = True
            else:
                total_custo += res["custo_total"]
                total_preco += res["preco_sugerido"]
        status_anterior = self.status
        if pendente and self.status in ("rascunho", "pendente_revisao"):
            self.status = "pendente_revisao"
        elif not pendente and self.status == "pendente_revisao":
            self.status = "rascunho"
        if self.pk and self.status != status_anterior:
            self.save(update_fields=["status"])
        return {"custo_total": q2(total_custo), "preco_total": q2(total_preco),
                "pendente_revisao": pendente, "detalhes": detalhes}


class QuoteItem(models.Model):
    quote = models.ForeignKey(Quote, on_delete=models.CASCADE, related_name="itens")
    produto = models.ForeignKey(Product, on_delete=models.SET_NULL, null=True, blank=True)
    descricao = models.CharField("Descrição", max_length=200)
    categoria = models.CharField("Categoria", max_length=80, blank=True)
    quantidade = models.PositiveIntegerField("Quantidade", default=1, validators=[MinValueValidator(1)])
    especificacoes = models.CharField("Especificações", max_length=300, blank=True,
                                      help_text="Ex.: 1000un frente e verso, 9x5cm")
    custo_unitario = models.DecimalField("Custo do insumo (unitário)", max_digits=12, decimal_places=4, default=Decimal(0))
    custo_acabamento = models.DecimalField("Acabamento", max_digits=12, decimal_places=2, default=Decimal(0))
    custo_mao_de_obra = models.DecimalField("Mão de obra", max_digits=12, decimal_places=2, default=Decimal(0))
    custo_embalagem = models.DecimalField("Embalagem", max_digits=12, decimal_places=2, default=Decimal(0))

    def save(self, *args, **kwargs):
        if self.produto_id and not self.categoria:
            self.categoria = self.produto.categoria
        if not self.descricao and self.produto_id:
            self.descricao = self.produto.nome
        super().save(*args, **kwargs)

    def calcular(self):
        return _calcular_item(self)


class Order(models.Model):
    STATUS = [(k, v) for k, v in ORDER_LABELS.items()]
    numero = models.CharField("Número único", max_length=32, unique=True, editable=False)
    quote = models.ForeignKey(Quote, on_delete=models.SET_NULL, null=True, blank=True, related_name="pedidos")
    cliente = models.ForeignKey(Client, on_delete=models.PROTECT, related_name="orders")
    status = models.CharField("Status", max_length=24, choices=STATUS, default="rascunho", db_index=True)
    prazo_prometido = models.DateTimeField("Prazo prometido", null=True, blank=True)
    responsavel = models.ForeignKey("core.Profile", on_delete=models.SET_NULL, null=True, blank=True,
                                    related_name="pedidos")
    aprovacao_registrada = models.BooleanField("Aprovação do cliente registrada", default=False)
    sinal_confirmado = models.BooleanField("Sinal confirmado por usuário", default=False)
    sinal_valor = models.DecimalField("Valor do sinal", max_digits=12, decimal_places=2, default=Decimal(0))
    excecao_justificativa = models.TextField("Justificativa de exceção (auditoria)", blank=True)
    motivo_cancelamento = models.TextField("Motivo do cancelamento", blank=True)
    criado_em = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-criado_em"]

    def save(self, *args, **kwargs):
        novo = not self.pk
        super().save(*args, **kwargs)
        if novo and not self.numero:
            self.numero = f"PED-{self.pk:04d}"
            super().save(update_fields=["numero"])

    def __str__(self):
        return f"{self.numero} — {self.cliente}"

    @property
    def total(self):
        if self.quote_id:
            return self.quote.recalcular()["preco_total"]
        return sum((Decimal(i.preco_unitario or 0) * i.quantidade for i in self.itens.all()), Decimal(0))

    @property
    def saldo(self):
        from apps.financeiro.models import CashEntry

        pago = CashEntry.objects.filter(pedido=self, tipo="entrada").aggregate(t=models.Sum("valor"))["t"] or Decimal(0)
        return q2(Decimal(self.total) - Decimal(pago))

    def gerar_tarefas_producao(self):
        from apps.producao.models import ProductionTask

        etapas = []
        itens = list(self.itens.all())
        if not itens and self.quote_id:
            itens = list(self.quote.itens.all())
        for item in itens:
            if item.produto_id:
                etapas += item.produto.lista_etapas
        for etapa in dict.fromkeys(etapas):
            ProductionTask.objects.get_or_create(pedido=self, etapa=etapa)


class OrderItem(models.Model):
    pedido = models.ForeignKey(Order, on_delete=models.CASCADE, related_name="itens")
    produto = models.ForeignKey(Product, on_delete=models.SET_NULL, null=True, blank=True)
    descricao = models.CharField("Descrição", max_length=200)
    categoria = models.CharField("Categoria", max_length=80, blank=True)
    quantidade = models.PositiveIntegerField("Quantidade", default=1, validators=[MinValueValidator(1)])
    preco_unitario = models.DecimalField("Preço unitário (da aprovação)", max_digits=12, decimal_places=2,
                                         default=Decimal(0))

    def save(self, *args, **kwargs):
        if self.produto_id and not self.categoria:
            self.categoria = self.produto.categoria
        super().save(*args, **kwargs)


class Campaign(models.Model):
    nome = models.CharField("Campanha/data sazonal", max_length=160)
    data_referencia = models.DateField("Data", null=True, blank=True)
    periodo_sugerido = models.CharField("Período sugerido", max_length=120, blank=True)
    publico = models.CharField("Público-alvo", max_length=160, blank=True)
    produtos = models.ManyToManyField(Product, blank=True, related_name="campanhas")
    materiais = models.TextField("Materiais sugeridos", blank=True)
    status = models.CharField("Status de planejamento", max_length=40, default="planejamento")
    notas = models.TextField(blank=True)

    def __str__(self):
        return self.nome
