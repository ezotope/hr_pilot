from django.contrib import admin
from .models import Agency, UploadBatch, WorkerLink


@admin.register(Agency)
class AgencyAdmin(admin.ModelAdmin):
	list_display = ("agency_code", "name", "is_active")
	list_filter = ("is_active",)
	search_fields = ("agency_code", "name")


@admin.register(UploadBatch)
class UploadBatchAdmin(admin.ModelAdmin):
	list_display = ("batch_code", "agency", "seq_no", "uploaded_by", "file_name", "document_count", "created_at")
	list_filter = ("agency", "created_at")
	search_fields = ("batch_code", "file_name", "uploaded_by__username")
	date_hierarchy = "created_at"


@admin.register(WorkerLink)
class WorkerLinkAdmin(admin.ModelAdmin):
	list_display = ("worker", "agency", "batch", "created_at")
	list_filter = ("agency", "batch", "created_at")
	search_fields = ("worker__surname", "worker__given_names", "worker__mrz_document_number", "batch__batch_code")
