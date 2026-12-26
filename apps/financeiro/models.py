from decimal import Decimal

from django.db import models
from django.utils import timezone


class CashEntry(models.Model):
    """Caixa: entradas/saidas. Pagamento so e confirmado por usuario (nunca por IA)."""

    TIPO_CHOICES = [("entrada", "Entrada"), ("saida", "Saída")]
    ORIGEM_CHOICES = [
        ("manual", "Manual"),
        ("importado", "Importado (planilha)"),
        ("pedido", "Vinculado a pedido"),
        ("recorrente", "Recebimento recorrente"),
    ]
    cliente = models.ForeignKey("agenda.Client", on_delete=models.SET_NULL, null=True, blank=True,
                                related_name="cash_entries")
    pedido = models.ForeignKey("comercial.Order", on_delete=models.SET_NULL, null=True, blank=True,
                               related_name="lancamentos")
    tipo = models.CharField("Tipo", max_length=16, choices=TIPO_CHOICES, default="entrada")
    categoria = models.CharField("Categoria", max_length=80, blank=True)
    descricao = models.CharField("Descrição/serviço", max_length=200, blank=True)
    valor = models.DecimalField("Valor", max_digits=12, decimal_places=2, default=Decimal(0))
    data = models.DateField("Data", default=timezone.localdate)
    forma_pagamento = models.CharField("Forma de pagamento", max_length=80, blank=True)
    origem = models.CharField("Origem", max_length=20, choices=ORIGEM_CHOICES, default="manual")
    chave_dedup = models.CharField("Chave de deduplicação (importação)", max_length=200, blank=True, db_index=True)
    comprovante_nome = models.CharField("Comprovante (nome)", max_length=200, blank=True)
    criado_em = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-data", "-criado_em"]
        verbose_name = "Lançamento de caixa"

    def __str__(self):
        sinal = "+" if self.tipo == "entrada" else "-"
        return f"{sinal} R$ {self.valor} — {self.descricao or self.categoria}"
