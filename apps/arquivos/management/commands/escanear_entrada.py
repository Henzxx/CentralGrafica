"""Scan agendavel da pasta de entrada (substitui o watcher.ps1 do Organizador).

Uso: python manage.py escanear_entrada [--pasta DIR] [--estavel-min N] [--recursivo]
Trava exclusiva via arquivo de lock (msvcrt no Windows), como no Organizador,
para duas execucoes simultaneas nao duplicarem registros.
"""
import os
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand

from apps.arquivos.services import escanear_pasta
from apps.core.models import AuditLog


class _Lock:
    def __init__(self, caminho: Path):
        self.caminho = caminho
        self.handle = None

    def __enter__(self):
        self.caminho.parent.mkdir(parents=True, exist_ok=True)
        self.handle = open(self.caminho, "a+")
        try:
            if os.name == "nt":
                import msvcrt

                msvcrt.locking(self.handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(self.handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            self.handle.close()
            raise RuntimeError(f"Outra varredura em andamento ({self.caminho}): {exc}") from exc
        return self

    def __exit__(self, *exc):
        if self.handle:
            self.handle.close()
        return False


class Command(BaseCommand):
    help = "Escaneia a pasta de entrada (INTAKE_DIR), registra FileAsset idempotente (substituicao do watcher)."

    def add_arguments(self, parser):
        parser.add_argument("--pasta", default=None, help="Padrao: settings.INTAKE_DIR")
        parser.add_argument("--estavel-min", type=float, default=None,
                            help="Ignora arquivos modificados ha menos de N minutos (padrao: INTAKE_JANELA_MINUTOS)")
        parser.add_argument("--recursivo", action="store_true", help="Varre subpastas (ex.: estrutura C:\\GRAFICA_FLUXO)")

    def handle(self, *args, **options):
        pasta = Path(options["pasta"]) if options["pasta"] else settings.INTAKE_DIR
        minutos = options["estavel_min"] if options["estavel_min"] is not None else settings.INTAKE_JANELA_MINUTOS
        lock_path = settings.BACKUP_DIR / "escanear_entrada.lock"
        try:
            with _Lock(lock_path):
                relatorio = escanear_pasta(
                    pasta, settings.MAX_UPLOAD_MB,
                    apenas_estaveis_min=minutos, recursivo=options["recursivo"])
        except RuntimeError as exc:
            self.stdout.write(self.style.WARNING(str(exc)))
            return
        contagem = {}
        for r in relatorio:
            contagem[r["status"]] = contagem.get(r["status"], 0) + 1
            self.stdout.write(f"  {r['status']}: {r['nome']}")
        AuditLog.objects.create(
            perfil="scan-agendado", acao="escanear_entrada", entidade="FileAsset",
            objeto_id="", depois={"pasta": str(pasta), "resumo": contagem})
        resumo = ", ".join(f"{k}={v}" for k, v in sorted(contagem.items())) or "nenhum arquivo"
        self.stdout.write(self.style.SUCCESS(f"Varredura concluida em {pasta}: {resumo}"))
