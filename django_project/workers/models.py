from django.db import models
from django.contrib.auth.models import User
from django.utils import timezone


class Agency(models.Model):
    name = models.CharField(max_length=200, verbose_name="Название агентства")
    agency_code = models.CharField(max_length=3, unique=True, verbose_name="Код агентства")
    is_active = models.BooleanField(default=True, verbose_name="Активно")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Агентство"
        verbose_name_plural = "Агентства"
        ordering = ['agency_code']

    def __str__(self):
        return f"{self.agency_code} - {self.name}"


class UploadBatch(models.Model):
    agency = models.ForeignKey(Agency, on_delete=models.CASCADE, verbose_name="Агентство")
    uploaded_by = models.ForeignKey(User, on_delete=models.CASCADE, verbose_name="Загрузил", null=True, blank=True)
    upload_time = models.DateTimeField(default=timezone.now, verbose_name="Время загрузки")
    file_name = models.CharField(max_length=255, default="", verbose_name="Имя файла")
    document_count = models.IntegerField(default=0, verbose_name="Количество документов")
    batch_code = models.CharField(max_length=10, unique=True, verbose_name="Код батча")
    seq_no = models.IntegerField(default=1, verbose_name="Номер последовательности")
    created_at = models.DateTimeField(default=timezone.now, verbose_name="Дата создания")
    updated_at = models.DateTimeField(default=timezone.now, verbose_name="Дата обновления")

    class Meta:
        verbose_name = "Загруженный батч"
        verbose_name_plural = "Загруженные батчи"
        ordering = ['-upload_time']

    def __str__(self):
        return f"{self.batch_code} - {self.agency.name} ({self.upload_time.strftime('%d.%m.%Y')})"


class Worker(models.Model):
    # Основные поля работника
    surname = models.CharField(max_length=100, verbose_name="Фамилия")
    given_names = models.CharField(max_length=100, verbose_name="Имя")
    date_of_birth = models.CharField(max_length=10, verbose_name="Дата рождения")
    date_of_expiry = models.CharField(max_length=10, verbose_name="Срок действия")
    mrz_document_number = models.CharField(max_length=50, verbose_name="Номер документа")
    nationality = models.CharField(max_length=3, verbose_name="Национальность")
    sex = models.CharField(max_length=1, verbose_name="Пол")
    
    # Связи с агентством и батчем
    agency = models.ForeignKey(Agency, on_delete=models.CASCADE, verbose_name="Агентство", null=True, blank=True)
    upload_batch = models.ForeignKey(UploadBatch, on_delete=models.CASCADE, verbose_name="Батч загрузки", null=True, blank=True)
    
    # Технические поля
    image_path = models.CharField(max_length=500, verbose_name="Путь к изображению")
    pdf_path = models.CharField(max_length=500, verbose_name="Путь к PDF", null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Работник"
        verbose_name_plural = "Работники"
        db_table = 'workers'  # Указываем существующую таблицу
        managed = False  # Django не будет управлять этой таблицей
        ordering = ['-created_at']

    def __str__(self):
        return f"{self.surname} {self.given_names} ({self.mrz_document_number})"


class WorkerLink(models.Model):
    worker = models.ForeignKey(Worker, on_delete=models.CASCADE, verbose_name="Работник")
    agency = models.ForeignKey(Agency, on_delete=models.CASCADE, verbose_name="Агентство")
    batch = models.ForeignKey(UploadBatch, on_delete=models.CASCADE, verbose_name="Батч")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "Связь работника"
        verbose_name_plural = "Связи работников"
        ordering = ['-created_at']

    def __str__(self):
        return f"{self.worker} - {self.agency} - {self.batch}"

