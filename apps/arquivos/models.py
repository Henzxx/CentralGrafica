from django.db import models
from django.utils import timezone


class FileAsset(models.Model):
    """Arquivo de cliente: original preservado, nunca executado, servido por rota autorizada."""

    ESTADO_CHOICES = [
        ("recebido", "Recebido"),
        ("revisao_manual", "Aguardando classificação/aprovação"),
        ("aprovado", "Aprovado para o pedido"),
        ("rejeitado", "Rejeitado"),
    ]
    nome_original = models.CharField("Nome original", max_length=300)
    caminho = models.CharField("Caminho interno (seguro)", max_length=500)
    extensao = models.CharField("Extensão", max_length=16, blank=True)
    tamanho_bytes = models.BigIntegerField("Tamanho (bytes)", default=0)
    sha256 = models.CharField("SHA-256", max_length=64, db_index=True)
    cliente = models.ForeignKey("agenda.Client", on_delete=models.SET_NULL, null=True, blank=True,
                                related_name="file_assets")
    cliente_legado = models.CharField("Cliente extraido (texto)", max_length=160, blank=True,
                                      help_text="Do nome do arquivo, metadado CDR ou sidecar do Organizador")
    info_extraida = models.JSONField("Info extraida (nome/sidecar)", default=dict, blank=True,
                                     help_text="parsear_info_nome + classificacao do sidecar .meta.json")
    pedido = models.ForeignKey("comercial.Order", on_delete=models.SET_NULL, null=True, blank=True,
                               related_name="arquivos")
    categoria_sugerida = models.CharField("Categoria sugerida", max_length=80, default="revisao_manual")
    categoria_aprovada = models.CharField("Categoria aprovada", max_length=80, blank=True)
    identificador_tema = models.CharField("Identificador do tema (triagem)", max_length=120, blank=True)
    detalhes_tecnicos = models.CharField("Detalhes técnicos (triagem)", max_length=160, blank=True)
    confianca_classificacao = models.CharField("Confiança da triagem", max_length=12, blank=True)
    motivo_classificacao = models.CharField("Motivo da triagem", max_length=300, blank=True)
    nome_sugerido = models.CharField("Nome sugerido p/ arquivamento", max_length=300, blank=True)
    estado_revisao = models.CharField("Estado da revisão", max_length=24, choices=ESTADO_CHOICES, default="recebido")
    preflight = models.JSONField("Checklist de pré-impressão", default=dict, blank=True)
    versao = models.PositiveIntegerField("Versão", default=1)
    aprovado_por = models.CharField("Aprovado/classificado por", max_length=120, blank=True)
    criado_em = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["-criado_em"]
        verbose_name = "Arquivo recebido"

    def __str__(self):
        return self.nome_original

    @property
    def categoria_final(self):
        return self.categoria_aprovada or self.categoria_sugerida


class ImportBatch(models.Model):
    arquivo_nome = models.CharField("Arquivo", max_length=300)
    sha256 = models.CharField("SHA-256 do arquivo", max_length=64, db_index=True)
    origem = models.CharField("Origem", max_length=80, default="csv")
    usuario = models.CharField("Usuário/perfil", max_length=120, blank=True)
    linhas_lidas = models.PositiveIntegerField(default=0)
    linhas_importadas = models.PositiveIntegerField(default=0)
    linhas_ignoradas = models.PositiveIntegerField(default=0)
    erros = models.JSONField("Erros por linha", default=list, blank=True)
    criado_em = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"Importação {self.arquivo_nome} ({self.linhas_importadas} importadas)"
