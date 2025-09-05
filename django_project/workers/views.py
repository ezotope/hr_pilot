from django.shortcuts import render, get_object_or_404, redirect
from django.http import HttpResponse, JsonResponse
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.db import transaction
from django.utils import timezone
import os
import zipfile
import tempfile
import shutil
from datetime import datetime
import json
import sys
from pathlib import Path

# Добавляем путь к родительской директории для импорта модулей
parent_dir = os.path.dirname(os.path.dirname(os.path.dirname(__file__)))
sys.path.insert(0, parent_dir)

print(f"Путь для импорта модулей: {parent_dir}")
print(f"Доступные файлы в родительской директории: {os.listdir(parent_dir) if os.path.exists(parent_dir) else 'Директория не существует'}")

# Также добавляем путь к текущей директории django_project
current_dir = os.path.dirname(os.path.dirname(__file__))
sys.path.insert(0, current_dir)
print(f"Добавлен путь к текущей директории: {current_dir}")

try:
    from mrz import extract_mrz
    from utils import render_pdf_to_images, save_uploaded_file
    print("Модули mrz и utils успешно импортированы")
except ImportError as e:
    print(f"Ошибка импорта модулей: {e}")
    # Если не можем импортировать, создаем заглушки
    def extract_mrz(*args, **kwargs): 
        print("Используется заглушка extract_mrz")
        return None
    def render_pdf_to_images(*args, **kwargs): 
        print("Используется заглушка render_pdf_to_images")
        return []
    def save_uploaded_file(*args, **kwargs): 
        print("Используется заглушка save_uploaded_file")
        return ""

from .models import Agency, UploadBatch, WorkerLink

# Импортируем функции для работы с БД
try:
    from db import init_db, upsert_worker, get_workers, get_worker, update_worker, delete_worker
    print("Модуль db успешно импортирован")
    # Инициализируем БД при импорте
    init_db()
    print("База данных инициализирована")
except ImportError as e:
    print(f"Ошибка импорта модуля db: {e}")
    # Если не можем импортировать, создаем заглушки
    def init_db(): 
        print("Используется заглушка init_db")
        pass
    def upsert_worker(*args, **kwargs): 
        print("Используется заглушка upsert_worker")
        pass
    def get_workers(): 
        print("Используется заглушка get_workers")
        return []
    def get_worker(*args, **kwargs): 
        print("Используется заглушка get_worker")
        return None
    def update_worker(*args, **kwargs): 
        print("Используется заглушка update_worker")
        pass
    def delete_worker(*args, **kwargs): 
        print("Используется заглушка delete_worker")
        pass


def format_mrz_date(mrz_date):
    """Конвертирует дату из формата YYMMDD в DD.MM.YYYY"""
    if not mrz_date or len(mrz_date) != 6:
        return mrz_date
    
    try:
        year = int(mrz_date[:2])
        month = int(mrz_date[2:4])
        day = int(mrz_date[4:6])
        
        # Предполагаем, что годы 00-29 относятся к 2000-2029, а 30-99 к 1930-1999
        if year < 30:
            year += 2000
        else:
            year += 1900
            
        return f"{day:02d}.{month:02d}.{year}"
    except:
        return mrz_date


def generate_batch_code(agency_code, seq_no):
    """Генерирует код батча в формате XXX777"""
    return f"{agency_code}{seq_no:03d}"


@login_required
def worker_upload(request):
    if request.method == 'POST':
        agency_id = request.POST.get('agency')
        uploaded_files = request.FILES.getlist('files') or []
        
        if not agency_id or not uploaded_files:
            messages.error(request, 'Выберите агентство и файлы для загрузки')
            return redirect('workers:upload')
        
        try:
            agency = Agency.objects.get(id=agency_id)
            last_batch = UploadBatch.objects.filter(agency=agency).order_by('-seq_no').first()
            seq_no = (last_batch.seq_no + 1) if last_batch else 1
            batch_code = generate_batch_code(agency.agency_code, seq_no)
            # Если несколько файлов, сохраняем перечень имён, иначе одно имя
            combined_file_name = ", ".join([f.name for f in uploaded_files[:3]]) + ("…" if len(uploaded_files) > 3 else "")
            batch = UploadBatch.objects.create(
                agency=agency,
                uploaded_by=request.user,
                file_name=combined_file_name if combined_file_name else "",
                document_count=0,
                batch_code=batch_code,
                seq_no=seq_no
            )
            
            workers_processed_total = 0
            for uploaded_file in uploaded_files:
                name_lc = uploaded_file.name.lower()
                if name_lc.endswith('.zip'):
                    workers_processed_total += process_zip_file(uploaded_file, agency, batch)
                elif name_lc.endswith('.pdf'):
                    workers_processed_total += process_pdf_file(uploaded_file, agency, batch)
                else:
                    workers_processed_total += process_image_file(uploaded_file, agency, batch)
            
            batch.document_count = workers_processed_total
            batch.save()
            messages.success(request, f'Обработано {workers_processed_total} документов. Батч: {batch_code}')
            return redirect('workers:upload')
        except Exception as e:
            messages.error(request, f'Ошибка при обработке файлов: {str(e)}')
            return redirect('workers:upload')
    
    agencies = Agency.objects.filter(is_active=True)
    return render(request, 'workers/upload.html', { 'agencies': agencies })


@login_required
def worker_list(request):
    agency_code = request.GET.get('agency') or None
    workers = get_workers(agency_code)
    agencies = Agency.objects.filter(is_active=True)
    return render(request, 'workers/list.html', { 'workers': workers, 'agencies': agencies, 'active_agency': agency_code })


def process_zip_file(uploaded_file, agency, batch):
    """Обрабатывает ZIP файл с изображениями"""
    workers_processed = 0
    
    with tempfile.TemporaryDirectory() as temp_dir:
        with zipfile.ZipFile(uploaded_file, 'r') as zip_ref:
            zip_ref.extractall(temp_dir)
        
        for root, dirs, files in os.walk(temp_dir):
            for file in files:
                if file.lower().endswith(('.png', '.jpg', '.jpeg', '.webp')):
                    file_path = os.path.join(root, file)
                    if process_single_image(file_path, agency, batch):
                        workers_processed += 1
    
    return workers_processed


def process_pdf_file(uploaded_file, agency, batch):
    """Обрабатывает PDF файл"""
    workers_processed = 0
    
    try:
        # Быстрый рендер PDF с умеренным DPI и ранней остановкой
        images = render_pdf_to_images(uploaded_file, dpi=220)
        for i, image in enumerate(images):
            if process_single_image(image, agency, batch):
                workers_processed += 1
                break
    except Exception as e:
        print(f"Ошибка при обработке PDF: {e}")
    
    return workers_processed


def process_image_file(uploaded_file, agency, batch):
    """Обрабатывает одиночное изображение"""
    if process_single_image(uploaded_file, agency, batch):
        return 1
    return 0


def process_single_image(image_file, agency, batch):
    """Обрабатывает одно изображение и создает запись работника"""
    try:
        print(f"Начинаем обработку изображения: {image_file}")
        
        # Извлекаем MRZ данные
        print("Пытаемся извлечь MRZ данные...")
        mrz_data = extract_mrz(image_file)
        print(f"MRZ данные: {mrz_data}")
        
        if not mrz_data:
            print("MRZ данные не найдены")
            return False
        
        # Сохраняем изображение
        print("Сохраняем изображение...")
        image_path = save_uploaded_file(image_file, 'images')
        print(f"Изображение сохранено: {image_path}")
        
        # Создаем работника в БД
        worker_data = {
            'surname': mrz_data.get('surname', ''),
            'given_names': mrz_data.get('given_names', ''),
            'date_of_birth': mrz_data.get('date_of_birth', ''),
            'date_of_expiry': mrz_data.get('date_of_expiry', ''),
            'mrz_document_number': mrz_data.get('mrz_document_number', ''),
            'nationality': mrz_data.get('nationality', ''),
            'sex': mrz_data.get('sex', ''),
            'image_path': image_path,
            'agency_code': getattr(agency, 'agency_code', None),
            'agency_name': getattr(agency, 'name', None),
        }
        
        print(f"Данные работника для сохранения: {worker_data}")
        
        # Добавляем в БД
        print("Сохраняем в базу данных...")
        worker_id = upsert_worker(worker_data)
        print(f"Работник сохранен с ID: {worker_id}")
        
        return True
        
    except Exception as e:
        import traceback
        print(f"Ошибка при обработке изображения: {e}")
        print(f"Полный traceback: {traceback.format_exc()}")
        return False


@login_required
def worker_detail(request, worker_id):
    worker = get_worker(worker_id)
    if not worker:
        messages.error(request, 'Работник не найден')
        return redirect('workers:list')
    
    if request.method == 'POST':
        if 'delete' in request.POST:
            # Удаляем работника
            delete_worker(worker_id)
            messages.success(request, 'Работник удален')
            return redirect('workers:list')
        elif 'edit' in request.POST:
            # Обновляем данные работника
            updated_data = {
                'surname': request.POST.get('surname'),
                'given_names': request.POST.get('given_names'),
                'date_of_birth': request.POST.get('date_of_birth'),
                'date_of_expiry': request.POST.get('date_of_expiry'),
                'mrz_document_number': request.POST.get('mrz_document_number'),
                'nationality': request.POST.get('nationality'),
                'sex': request.POST.get('sex'),
            }
            update_worker(worker_id, updated_data)
            messages.success(request, 'Данные обновлены')
            return redirect('workers:detail', worker_id=worker_id)
    
    context = {
        'worker': worker,
    }
    return render(request, 'workers/detail.html', context)


@login_required
def worker_export_csv(request):
    workers = get_workers()
    
    import csv
    from django.http import HttpResponse
    
    response = HttpResponse(content_type='text/csv; charset=utf-8')
    response['Content-Disposition'] = 'attachment; filename="workers.csv"'
    
    writer = csv.writer(response)
    writer.writerow(['Фамилия', 'Имя', 'Дата рождения', 'Срок действия', 'Номер документа', 'Национальность', 'Пол'])
    
    for worker in workers:
        writer.writerow([
            worker.get('surname', ''),
            worker.get('given_names', ''),
            format_mrz_date(worker.get('date_of_birth', '')),
            format_mrz_date(worker.get('date_of_expiry', '')),
            worker.get('mrz_document_number', ''),
            worker.get('nationality', ''),
            worker.get('sex', ''),
        ])
    
    return response


@login_required
def worker_export_excel(request):
    workers = get_workers()
    
    from openpyxl import Workbook
    from django.http import HttpResponse
    
    wb = Workbook()
    ws = wb.active
    ws.title = "Работники"
    
    # Заголовки
    headers = ['Фамилия', 'Имя', 'Дата рождения', 'Срок действия', 'Номер документа', 'Национальность', 'Пол']
    for col, header in enumerate(headers, 1):
        ws.cell(row=1, column=col, value=header)
    
    # Данные
    for row, worker in enumerate(workers, 2):
        ws.cell(row=row, column=1, value=worker.get('surname', ''))
        ws.cell(row=row, column=2, value=worker.get('given_names', ''))
        ws.cell(row=row, column=3, value=format_mrz_date(worker.get('date_of_birth', '')))
        ws.cell(row=row, column=4, value=format_mrz_date(worker.get('date_of_expiry', '')))
        ws.cell(row=row, column=5, value=worker.get('mrz_document_number', ''))
        ws.cell(row=row, column=6, value=worker.get('nationality', ''))
        ws.cell(row=row, column=7, value=worker.get('sex', ''))
    
    response = HttpResponse(content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
    response['Content-Disposition'] = 'attachment; filename="workers.xlsx"'
    wb.save(response)
    
    return response


@login_required
def worker_delete(request, worker_id):
    if request.method == 'POST':
        delete_worker(worker_id)
        messages.success(request, 'Работник удален')
        return redirect('workers:list')
    
    worker = get_worker(worker_id)
    context = {'worker': worker}
    return render(request, 'workers/delete_confirm.html', context)


@login_required
def worker_image_view(request, worker_id):
    worker = get_worker(worker_id)
    if not worker or not worker.get('image_path'):
        return HttpResponse('Изображение не найдено', status=404)
    
    image_path = worker['image_path']
    if not os.path.exists(image_path):
        return HttpResponse('Файл не найден', status=404)
    
    with open(image_path, 'rb') as f:
        response = HttpResponse(f.read(), content_type='image/jpeg')
        response['Content-Disposition'] = 'inline'
        return response


@login_required
def worker_pdf_download(request, worker_id):
    worker = get_worker(worker_id)
    if not worker or not worker.get('image_path'):
        return HttpResponse('Изображение не найдено', status=404)
    
    image_path = worker['image_path']
    if not os.path.exists(image_path):
        return HttpResponse('Файл не найден', status=404)
    
    # Создаем PDF с изображением
    from reportlab.pdfgen import canvas
    from reportlab.lib.pagesizes import A4
    from PIL import Image
    
    response = HttpResponse(content_type='application/pdf')
    response['Content-Disposition'] = f'attachment; filename="passport_{worker_id}.pdf"'
    
    # Создаем PDF
    p = canvas.Canvas(response, pagesize=A4)
    
    # Добавляем изображение
    try:
        img = Image.open(image_path)
        img_width, img_height = img.size
        
        # Масштабируем под страницу A4
        page_width, page_height = A4
        scale = min(page_width / img_width, page_height / img_height) * 0.8
        
        new_width = img_width * scale
        new_height = img_height * scale
        
        # Центрируем изображение
        x = (page_width - new_width) / 2
        y = (page_height - new_height) / 2
        
        p.drawImage(image_path, x, y, width=new_width, height=new_height)
        
    except Exception as e:
        p.drawString(100, 500, f"Ошибка при добавлении изображения: {str(e)}")
    
    p.showPage()
    p.save()
    
    return response
