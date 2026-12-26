"""Importador idempotente da Central pessoal (Artifact).

Uso: python manage.py importar_central_legada exportacao.json
Formato esperado (exportacao manual da Central):
{"itens": [{"id": "...", "titulo": "...", "tipo": "...", "area": "...", "quem": "eu|claude",
            "cliente": "...", "data": "AAAA-MM-DD", "hora": "HH:MM", "notas": "...", "feito": false}],
 "recebimentos": [{"id": "...", "cliente": "...", "dia": 10, "valor": 500.0, "notas": "...",
                   "recebidos": {"2026-12": true}}]}
Reexecutar nao duplica (legacy_id). Nao acessa o banco privado do Artifact.
"""
import json
from decimal import Decimal

from django.core.management.base import BaseCommand, CommandError

from apps.agenda.models import Client, RecurringReceivable, WorkItem


class Command(BaseCommand):
    help = "Importa exportacao JSON da Central pessoal (itens/recebimentos), idempotente por legacy_id."

    def add_arguments(self, parser):
        parser.add_argument("arquivo")

    def handle(self, *args, **options):
        try:
            with open(options["arquivo"], encoding="utf-8") as f:
                dados = json.load(f)
        except (OSError, json.JSONDecodeError) as exc:
            raise CommandError(f"Nao foi possivel ler {options['arquivo']}: {exc}") from exc
        n_itens = n_recs = ignorados = 0
        for item in dados.get("itens", []):
            legacy_id = str(item.get("id") or "")
            if not item.get("titulo") or (legacy_id and WorkItem.objects.filter(legacy_id=legacy_id).exists()):
                ignorados += 1
                continue
            cliente = None
            if item.get("cliente"):
                cliente = Client.objects.filter(nome__iexact=item["cliente"]).first()
            WorkItem.objects.create(
                legacy_id=legacy_id, titulo=str(item["titulo"])[:200],
                tipo=item.get("tipo") or "tarefa", area=item.get("area") or "",
                quem="claude" if item.get("quem") == "claude" else "eu",
                cliente=cliente, cliente_legado="" if cliente else (item.get("cliente") or ""),
                data=item.get("data") or None, hora=item.get("hora") or None,
                notas=item.get("notas") or "", status="concluido" if item.get("feito") else "pendente",
                origem="central_legada")
            n_itens += 1
        for rec in dados.get("recebimentos", []):
            legacy_id = str(rec.get("id") or "")
            if legacy_id and RecurringReceivable.objects.filter(legacy_id=legacy_id).exists():
                ignorados += 1
                continue
            cliente = None
            if rec.get("cliente"):
                cliente = Client.objects.filter(nome__iexact=rec["cliente"]).first()
            RecurringReceivable.objects.create(
                legacy_id=legacy_id, cliente=cliente,
                cliente_legado="" if cliente else (rec.get("cliente") or ""),
                dia=int(rec.get("dia") or 1), valor=Decimal(str(rec.get("valor") or 0)),
                notas=rec.get("notas") or "", recebidos_por_mes=rec.get("recebidos") or {})
            n_recs += 1
        self.stdout.write(self.style.SUCCESS(
            f"Importados: {n_itens} itens, {n_recs} recebimentos. Ignorados/duplicados: {ignorados}."))
