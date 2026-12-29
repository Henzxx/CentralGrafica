"""Varredura agendada da pasta de downloads do WhatsApp (TRIAGEM 17h).

Uso: python manage.py escanear_whatsapp [--fonte DIR] [--destino DIR] [--estavel-min N] [--nao-recursivo]
Ingere cópia em INTAKE_DIR/uploads (dedup SHA-256 antes de copiar); original nunca é movido.
"""
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand

from apps.arquivos.management.commands.escanear_entrada import _Lock
from apps.arquivos.services import ingestar_downloads
from apps.core.models import AuditLog


class Command(BaseCommand):
    help = "Ingere arquivos da pasta de downloads (WhatsApp) com triagem MEGACÓPIAS."

    def add_arguments(self, parser):
        parser.add_argument("--fonte", default=None, help="Padrao: settings.DOWNLOAD_DIR")
        parser.add_argument("--destino", default=None, help="Padrao: settings.INTAKE_DIR")
        parser.add_argument("--estavel-min", type=float, default=None,
                            help="Ignora arquivos modificados ha menos de N minutos (padrao: INTAKE_JANELA_MINUTOS)")
        parser.add_argument("--nao-recursivo", action="store_true", help="Nao varre subpastas")

    def handle(self, *args, **options):
        fonte = Path(options["fonte"]) if options["fonte"] else Path(getattr(settings, "DOWNLOAD_DIR", ""))
        destino = Path(options["destino"]) if options["destino"] else settings.INTAKE_DIR
        minutos = options["estavel_min"] if options["estavel_min"] is not None else settings.INTAKE_JANELA_MINUTOS
        lock_path = settings.BACKUP_DIR / "escanear_whatsapp.lock"
        try:
            with _Lock(lock_path):
                relatorio = ingestar_downloads(fonte, destino, janela_minutos=minutos,
                                               recursivo=not options["nao_recursivo"])
        except RuntimeError as exc:
            self.stdout.write(self.style.WARNING(str(exc)))
            return
        contagem = {}
        for r in relatorio:
            contagem[r["status"]] = contagem.get(r["status"], 0) + 1
            self.stdout.write(f"  {r['status']}: {r['nome']}")
        AuditLog.objects.create(
            perfil="scan-whatsapp", acao="escanear_whatsapp", entidade="FileAsset",
            objeto_id="", depois={"fonte": str(fonte), "destino": str(destino), "resumo": contagem})
        resumo = ", ".join(f"{k}={v}" for k, v in sorted(contagem.items())) or "nenhum arquivo"
        self.stdout.write(self.style.SUCCESS(f"Varredura WhatsApp concluida em {fonte}: {resumo}"))
