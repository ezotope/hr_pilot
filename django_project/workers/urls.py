from django.urls import path
from . import views

app_name = 'workers'

urlpatterns = [
    path('', views.worker_list, name='list'),
    path('upload/', views.worker_upload, name='upload'),
    path('<int:worker_id>/', views.worker_detail, name='detail'),
    path('export/csv/', views.worker_export_csv, name='export_csv'),
    path('export/excel/', views.worker_export_excel, name='export_excel'),
    path('<int:worker_id>/delete/', views.worker_delete, name='delete'),
    path('<int:worker_id>/image/', views.worker_image_view, name='image'),
    path('<int:worker_id>/pdf/', views.worker_pdf_download, name='pdf'),
]
