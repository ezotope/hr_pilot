import io
import zipfile
from pathlib import Path
from typing import List, Tuple

from PIL import Image, ImageOps

IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".tif", ".tiff", ".bmp", ".webp"}


def pil_from_bytes(data: bytes) -> Image.Image:
	return Image.open(io.BytesIO(data))


def exif_autorotate(im: Image.Image) -> Image.Image:
	return ImageOps.exif_transpose(im)


def ensure_landscape(im: Image.Image) -> Image.Image:
	w, h = im.size
	return im.rotate(-90, expand=True) if h > w else im


def preprocess_for_mrz(im: Image.Image) -> Image.Image:
	from skimage import exposure
	from skimage.filters import threshold_otsu
	import numpy as np
	g = ImageOps.grayscale(im)
	g = ImageOps.autocontrast(g)
	arr = np.asarray(g)
	arr = exposure.equalize_adapthist(arr, clip_limit=0.03)
	arr = (arr * 255).astype("uint8")
	try:
		thr = threshold_otsu(arr)
		bw = (arr > thr) * 255
		return Image.fromarray(bw.astype("uint8"))
	except Exception:
		return Image.fromarray(arr)


def rotate(im: Image.Image, angle: int) -> Image.Image:
	return im.rotate(angle, expand=True)


def crop_bottom(im: Image.Image, ratio_from: float = 0.6) -> Image.Image:
	w, h = im.size
	ystart = int(h * ratio_from)
	return im.crop((0, ystart, w, h))


def split_halves(im: Image.Image) -> List[Image.Image]:
	w, h = im.size
	if w < h * 1.3:
		return []
	mid = w // 2
	left = im.crop((0, 0, mid, h))
	right = im.crop((mid, 0, w, h))
	return [left, right]


def render_pdf_pages_from_bytes(pdf_bytes: bytes, dpi: int) -> List[Image.Image]:
	import fitz  # PyMuPDF
	zoom = dpi / 72.0
	pages: List[Image.Image] = []
	with fitz.open(stream=pdf_bytes, filetype="pdf") as doc:
		mat = fitz.Matrix(zoom, zoom)
		# Рендерим только первые 3 страницы для скорости
		max_pages = min(doc.page_count, 3)
		for i in range(max_pages):
			page = doc.load_page(i)
			pix = page.get_pixmap(matrix=mat, alpha=False)
			pages.append(Image.open(io.BytesIO(pix.tobytes("png"))))
	return pages


def extract_zip_image_bytes(zip_bytes: bytes) -> List[Tuple[str, bytes]]:
	items: List[Tuple[str, bytes]] = []
	with zipfile.ZipFile(io.BytesIO(zip_bytes)) as zf:
		for member in zf.infolist():
			if member.is_dir():
				continue
			name = Path(member.filename)
			if not (name.suffix.lower() in IMAGE_EXTS):
				continue
			with zf.open(member) as f:
				items.append((name.name, f.read()))
	return items


def save_final_image(im: Image.Image, images_dir: Path, base_name: str, fmt: str = "webp", quality: int = 85) -> Path:
	images_dir.mkdir(parents=True, exist_ok=True)
	stem = Path(base_name).stem
	out = images_dir / f"{stem}.{fmt}"
	idx = 1
	while out.exists():
		out = images_dir / f"{stem}_{idx}.{fmt}"
		idx += 1
	params = {}
	if fmt.lower() in {"jpeg", "jpg", "webp"}:
		params["quality"] = quality
		params["optimize"] = True
	im = im.convert("RGB") if fmt.lower() in {"jpeg", "jpg", "webp"} else im


def save_uploaded_file(uploaded_file, subdir: str = "images") -> str:
	"""Сохраняет файл (UploadedFile | str | Path) в MEDIA_ROOT/subdir и возвращает АБСОЛЮТНЫЙ путь.

	Поддерживает Django UploadedFile и путь к существующему файлу (копирование).
	"""
	import os, shutil
	from django.conf import settings
	
	media_dir = Path(settings.MEDIA_ROOT) / subdir
	media_dir.mkdir(parents=True, exist_ok=True)
	
	# Определяем исходное имя для расширения
	try:
		orig_name = uploaded_file.name  # UploadedFile
	except AttributeError:
		orig_name = str(uploaded_file)
	file_ext = Path(orig_name).suffix or ".bin"
	
	import uuid
	filename = f"{uuid.uuid4()}{file_ext}"
	file_path = media_dir / filename
	
	# Сохранение
	if hasattr(uploaded_file, "chunks"):
		with open(file_path, 'wb+') as destination:
			for chunk in uploaded_file.chunks():
				destination.write(chunk)
	else:
		src_path = Path(uploaded_file)
		if not src_path.exists():
			raise FileNotFoundError(f"Source file not found: {src_path}")
		shutil.copyfile(src_path, file_path)
	
	return str(file_path)


def render_pdf_to_images(pdf_file, dpi: int = 300, max_pages: int = 10) -> List[str]:
	"""Конвертирует PDF в изображения и возвращает список путей к файлам"""
	import tempfile
	import os
	
	# Читаем PDF файл
	pdf_bytes = pdf_file.read()
	pdf_file.seek(0)  # Сбрасываем позицию для возможного повторного чтения
	
	# Конвертируем страницы в изображения
	images = render_pdf_pages_from_bytes(pdf_bytes, dpi)
	
	# Сохраняем изображения
	saved_paths = []
	for i, img in enumerate(images[:max_pages]):
		if img:
			# Сохраняем во временный файл
			with tempfile.NamedTemporaryFile(suffix='.png', delete=False) as tmp_file:
				img.save(tmp_file.name, 'PNG')
				saved_paths.append(tmp_file.name)
	
	return saved_paths
	im.save(out, format=fmt.upper(), **params)
	return out
