from django.contrib import admin

from .models import FileAsset, ImportBatch

admin.site.register(FileAsset)
admin.site.register(ImportBatch)
