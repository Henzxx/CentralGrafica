"""Backup local consistente: dumpdata (banco) + manifesto de arquivos gerenciados, em ZIP datado."""
import zipfile
from datetime import datetime

from django.conf import settings
from django.core import serializers
from django.core.management.base import BaseCommand


class Command(BaseCommand):
    help = "Gera ZIP em backups/ com dump do banco e lista de arquivos (copiar manualmente p/ Drive)."

    def handle(self, *args, **options):
        destino_dir = settings.BACKUP_DIR
        destino_dir.mkdir(parents=True, exist_ok=True)
        carimbo = datetime.now().strftime("%Y%m%d-%H%M%S")
        destino = destino_dir / f"centralgrafica-backup-{carimbo}.zip"
        dados = serializers.serialize("json", [])
        from apps.agenda.models import Client, RecurringReceivable, WorkItem
        from apps.arquivos.models import FileAsset, ImportBatch
        from apps.comercial.models import Order, Quote
        from apps.core.models import AuditLog, Profile
        from apps.financeiro.models import CashEntry
        from apps.producao.models import ProductionTask

        modelos = [Profile, AuditLog, Client, WorkItem, RecurringReceivable, Quote, Order,
                   CashEntry, ProductionTask, FileAsset, ImportBatch]
        objetos = []
        for m in modelos:
            objetos.extend(m.objects.all())
        dados = serializers.serialize("json", objetos)
        with zipfile.ZipFile(destino, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr("banco.json", dados)
            manifesto = []
            media = settings.MEDIA_ROOT
            if media.exists():
                for p in media.rglob("*"):
                    if p.is_file():
                        z.write(p, f"media/{p.relative_to(media)}")
                        manifesto.append(str(p.relative_to(media)))
            z.writestr("manifesto_arquivos.txt", "\n".join(manifesto))
            z.writestr("LEIA-ME.txt",
                       "Restaurar: instalar deps, migrar, loaddata banco.json (ver README). "
                       "Criptografar antes de enviar a qualquer nuvem. Testar restauracao periodicamente.")
        self.stdout.write(self.style.SUCCESS(f"Backup criado: {destino}"))
