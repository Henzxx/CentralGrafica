from django.contrib import admin

from .models import Client, RecurringReceivable, WorkItem

admin.site.register(Client)
admin.site.register(WorkItem)
admin.site.register(RecurringReceivable)
