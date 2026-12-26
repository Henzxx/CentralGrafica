from django.db import models
from django.utils import timezone

ETAPAS_QUADRO = [
    "aguardando_arquivo", "conferencia", "aguardando_material", "fila_producao",
    "em_producao", "acabamento", "revisao", "pronto", "entregue",
]
ETAPA_LABELS = {
    "aguardando_arquivo": "Aguardando arquivo",
    "conferencia": "Conferência",
    "aguardando_material": "Aguardando material/terceiro",
    "fila_producao": "Na fila de produção",
    "em_producao": "Em produção",
    "acabamento": "Acabamento",
    "revisao": "Revisão",
    "pronto": "Pronto",
    "entregue": "Entregue",
    # etapas vindas do catalogo (Product.etapas) caem aqui:
    "producao": "Em produção",
    "entrega": "Entrega",
}


class ProductionTask(models.Model):
    STATUS = [
        ("pendente", "Pendente"),
        ("em_andamento", "Em andamento"),
        ("bloqueada", "Bloqueada"),
        ("concluida", "Concluída"),
    ]
    pedido = models.ForeignKey("comercial.Order", on_delete=models.CASCADE, related_name="tarefas_producao")
    etapa = models.CharField("Etapa", max_length=80)
    responsavel = models.ForeignKey("core.Profile", on_delete=models.SET_NULL, null=True, blank=True,
                                    related_name="tarefas_producao")
    status = models.CharField("Status", max_length=20, choices=STATUS, default="pendente")
    iniciado_em = models.DateTimeField(null=True, blank=True)
    concluido_em = models.DateTimeField(null=True, blank=True)
    retrabalho = models.PositiveIntegerField("Retrabalhos", default=0)
    motivo_bloqueio = models.CharField("Motivo de bloqueio", max_length=300, blank=True)
    observacoes = models.TextField(blank=True)

    class Meta:
        ordering = ["pedido__prazo_prometido", "id"]
        unique_together = [("pedido", "etapa")]

    def __str__(self):
        return f"{self.pedido.numero} — {self.etapa_label}"

    @property
    def etapa_label(self):
        return ETAPA_LABELS.get(self.etapa, self.etapa.replace("_", " ").title())

    def iniciar(self):
        self.status = "em_andamento"
        self.iniciado_em = self.iniciado_em or timezone.now()
        self.save(update_fields=["status", "iniciado_em"])

    def concluir(self):
        self.status = "concluida"
        self.concluido_em = timezone.now()
        self.save(update_fields=["status", "concluido_em"])
