from django.db import models
from django.utils import timezone


class Profile(models.Model):
    """Perfil sem senha (AUTH_MODE=profiles). Identificacao fraca: NAO e autenticacao."""

    ROLE_CHOICES = [
        ("administrador", "Administrador"),
        ("atendimento", "Atendimento/Comercial"),
        ("producao", "Produção"),
        ("consulta", "Consulta"),
    ]
    nome = models.CharField("Nome", max_length=80, unique=True)
    papel = models.CharField("Papel", max_length=32, choices=ROLE_CHOICES, default="atendimento")
    ativo = models.BooleanField("Ativo", default=True)
    criado_em = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "Perfil"
        ordering = ["nome"]

    def __str__(self):
        return f"{self.nome} ({self.get_papel_display()})"

    @property
    def pode_excecao_producao(self):
        return self.papel in ("administrador", "producao")


class AuditLog(models.Model):
    perfil = models.CharField("Perfil", max_length=120, blank=True)
    acao = models.CharField("Ação", max_length=80)
    entidade = models.CharField("Entidade", max_length=80)
    objeto_id = models.CharField("ID do objeto", max_length=64, blank=True)
    antes = models.JSONField("Antes (resumo)", default=dict, blank=True)
    depois = models.JSONField("Depois (resumo)", default=dict, blank=True)
    origem = models.CharField("Origem", max_length=120, blank=True)
    criado_em = models.DateTimeField(default=timezone.now, db_index=True)

    class Meta:
        ordering = ["-criado_em"]
        verbose_name = "Registro de auditoria"

    def __str__(self):
        return f"{self.acao} {self.entidade}#{self.objeto_id} por {self.perfil or '-'}"


def registrar_auditoria(request, acao, entidade, objeto_id="", antes=None, depois=None):
    perfil = ""
    if request is not None:
        perfil = getattr(request, "perfil_nome", "") or request.session.get("perfil_nome", "")
    AuditLog.objects.create(
        perfil=perfil or "nao identificado",
        acao=acao,
        entidade=entidade,
        objeto_id=str(objeto_id),
        antes=antes or {},
        depois=depois or {},
        origem=getattr(request, "META", {}).get("REMOTE_ADDR", "") if request else "",
    )
