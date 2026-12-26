from django.contrib import admin

from .models import AuditLog, Profile

admin.site.register(Profile)


@admin.register(AuditLog)
class AuditLogAdmin(admin.ModelAdmin):
    list_display = ("criado_em", "acao", "entidade", "objeto_id", "perfil")
    readonly_fields = [f.name for f in AuditLog._meta.fields]
