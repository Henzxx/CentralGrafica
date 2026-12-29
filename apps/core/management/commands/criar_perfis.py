"""Cria apenas os 4 perfis-papel padrão (sem nenhum dado fictício de negócio). Idempotente."""
from django.core.management.base import BaseCommand

from apps.core.models import Profile

PERFIS = [
    ("Administrador", "administrador"),
    ("Atendimento", "atendimento"),
    ("Producao", "producao"),
    ("Consulta", "consulta"),
]


class Command(BaseCommand):
    help = "Cria os perfis-papel padrao (Administrador/Atendimento/Producao/Consulta). Idempotente."

    def handle(self, *args, **options):
        criados = 0
        for nome, papel in PERFIS:
            _, criado = Profile.objects.get_or_create(nome=nome, defaults={"papel": papel})
            criados += int(criado)
        self.stdout.write(self.style.SUCCESS(
            f"Perfis OK: {Profile.objects.count()} cadastrado(s), {criados} criado(s) nesta execução."))
