import re
from decimal import Decimal

from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.utils import timezone


def normalizar_telefone(valor: str) -> str:
    return re.sub(r"\D", "", valor or "")


class Client(models.Model):
    nome = models.CharField("Nome/identificação", max_length=160)
    telefone = models.CharField("Telefone", max_length=32, blank=True)
    telefone_normalizado = models.CharField(max_length=20, blank=True, editable=False, db_index=True)
    email = models.EmailField("E-mail", blank=True)
    observacoes = models.TextField("Observações", blank=True)
    ativo = models.BooleanField("Ativo", default=True)  # exclusao logica
    criado_em = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["nome"]
        verbose_name = "Cliente"

    def save(self, *args, **kwargs):
        self.telefone_normalizado = normalizar_telefone(self.telefone)
        super().save(*args, **kwargs)

    def __str__(self):
        return self.nome

    @property
    def possiveis_duplicados(self):
        if not self.telefone_normalizado:
            return Client.objects.none()
        return Client.objects.filter(telefone_normalizado=self.telefone_normalizado, ativo=True).exclude(pk=self.pk)

    def total_vendido(self):
        from apps.financeiro.models import CashEntry

        return CashEntry.objects.filter(cliente=self, tipo="entrada").aggregate(
            t=models.Sum("valor"))["t"] or Decimal(0)

    def historico(self):
        return {
            "orcamentos": self.quotes.order_by("-criado_em"),
            "pedidos": self.orders.order_by("-criado_em"),
            "caixa": self.cash_entries.order_by("-data"),
            "arquivos": self.file_assets.order_by("-criado_em"),
            "tarefas": self.work_items.order_by("-criado_em"),
        }

    def produtos_comprados(self):
        cats = set()
        for item in self.orders.values_list("itens__categoria", flat=True):
            if item:
                cats.add(item)
        for item in self.quotes.values_list("itens__categoria", flat=True):
            if item:
                cats.add(item)
        return sorted(cats)


class WorkItem(models.Model):
    """Evolucao de `itens` da Central pessoal: mesmos tipos/quem, mais vinculos."""

    TIPO_CHOICES = [
        ("compromisso", "Compromisso"),
        ("tarefa", "Afazer"),
        ("reuniao", "Reunião"),
        ("captacao", "Captação"),
    ]
    QUEM_CHOICES = [("eu", "Eu faço"), ("claude", "Claude faz")]  # legado preservado
    STATUS_CHOICES = [
        ("pendente", "Pendente"),
        ("em_andamento", "Em andamento"),
        ("concluido", "Concluído"),
        ("cancelado", "Cancelado"),
    ]
    PRIORIDADE_CHOICES = [("baixa", "Baixa"), ("normal", "Normal"), ("alta", "Alta")]

    titulo = models.CharField("Título", max_length=200)
    tipo = models.CharField("Tipo", max_length=20, choices=TIPO_CHOICES, default="tarefa")
    area = models.CharField("Área", max_length=40, blank=True, help_text="Ex.: conteudo, trafego (configurável)")
    quem = models.CharField("Quem (legado)", max_length=16, choices=QUEM_CHOICES, default="eu")
    responsavel = models.ForeignKey(
        "core.Profile", on_delete=models.SET_NULL, null=True, blank=True, related_name="tarefas")
    cliente = models.ForeignKey(Client, on_delete=models.SET_NULL, null=True, blank=True, related_name="work_items")
    cliente_legado = models.CharField("Cliente (legado, texto)", max_length=120, blank=True)
    pedido = models.ForeignKey(
        "comercial.Order", on_delete=models.SET_NULL, null=True, blank=True, related_name="tarefas")
    data = models.DateField("Data", null=True, blank=True)
    hora = models.TimeField("Hora", null=True, blank=True)
    prazo_final = models.DateTimeField("Prazo final", null=True, blank=True)
    prioridade = models.CharField("Prioridade", max_length=16, choices=PRIORIDADE_CHOICES, default="normal")
    status = models.CharField("Status", max_length=20, choices=STATUS_CHOICES, default="pendente")
    notas = models.TextField("Notas", blank=True)
    feito = models.BooleanField("Feito (legado)", default=False)
    origem = models.CharField("Origem", max_length=40, default="manual")
    legacy_id = models.CharField("ID legado (Artifact)", max_length=64, blank=True, db_index=True)
    criado_em = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["data", "hora", "titulo"]
        verbose_name = "Item da agenda"
        indexes = [models.Index(fields=["data", "status"])]

    def __str__(self):
        return self.titulo

    def save(self, *args, **kwargs):
        self.feito = self.status == "concluido"
        super().save(*args, **kwargs)


class RecurringReceivable(models.Model):
    """Evolucao de `recebimentos`: cliente, dia (1-31), valor, notas, recebidos_por_mes {AAAA-MM: bool}."""

    cliente = models.ForeignKey(Client, on_delete=models.SET_NULL, null=True, blank=True,
                                related_name="recebimentos_recorrentes")
    cliente_legado = models.CharField("Cliente (legado, texto)", max_length=160, blank=True)
    dia = models.IntegerField("Dia do mês", validators=[MinValueValidator(1), MaxValueValidator(31)])
    valor = models.DecimalField("Valor", max_digits=12, decimal_places=2, default=Decimal(0))
    notas = models.TextField("Notas", blank=True)
    recebidos_por_mes = models.JSONField("Recebidos por mês", default=dict, blank=True)
    ativo = models.BooleanField("Ativo", default=True)
    legacy_id = models.CharField("ID legado (Artifact)", max_length=64, blank=True, db_index=True)

    class Meta:
        verbose_name = "Recebimento recorrente"

    def __str__(self):
        return f"{self.cliente or self.cliente_legado} — dia {self.dia}"

    @property
    def nome_cliente(self):
        return str(self.cliente) if self.cliente_id else self.cliente_legado

    def recebido_em(self, ym: str) -> bool:
        return bool(self.recebidos_por_mes.get(ym))

    def marcar(self, ym: str, recebido: bool = True):
        dados = dict(self.recebidos_por_mes or {})
        dados[ym] = recebido
        self.recebidos_por_mes = dados
        self.save(update_fields=["recebidos_por_mes"])
