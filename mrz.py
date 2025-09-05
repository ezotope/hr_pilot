from pathlib import Path
from typing import Any, Dict, Optional, Union
import re
from collections import Counter

from passporteye import read_mrz
from PIL import Image
import time


def normalize(value: Optional[str]) -> Optional[str]:
	if value is None:
		return None
	value = value.strip()
	return value or None


def clean_doc_number(s: Optional[str]) -> Optional[str]:
	if not s:
		return None
	s = s.upper()
	return re.sub(r"[^A-Z0-9]", "", s)


def _tokenize_mrz_name(raw: Optional[str]) -> list[str]:
	if not raw:
		return []
	s = raw.upper().strip()
	s = re.sub(r"[^A-Z]+", "<", s)
	tokens = [t for t in s.split("<") if t]
	return tokens


def _is_good_name_token(token: str) -> bool:
	if not token:
		return False
	if len(token) > 30:
		return False
	if re.search(r"[^A-Z]", token):
		return False
	most_common = Counter(token).most_common(1)[0][1]
	if len(token) >= 4 and (most_common / len(token)) > 0.6:
		return False
	return True


def clean_name_field(s: Optional[str], keep_two: bool = False) -> Optional[str]:
	tokens = _tokenize_mrz_name(s)
	good = [t for t in tokens if _is_good_name_token(t)]
	if not good:
		return None
	if keep_two and len(good) > 1:
		return f"{good[0]} {good[1]}"
	return good[0]


def clean_code3(s: Optional[str]) -> Optional[str]:
	if not s:
		return None
	s = s.upper()
	m = re.match(r"^[A-Z]{3}$", s)
	return s if m else None


def clean_date_YYMMDD(s: Optional[str]) -> Optional[str]:
	if not s:
		return None
	s = re.sub(r"[^0-9]", "", s)
	return s[:6] if len(s) >= 6 else s or None


def _is_plausible(m: Dict[str, Any]) -> bool:
	if not m.get("mrz_document_number"):
		return False
	if not m.get("date_of_birth") or len(m["date_of_birth"]) != 6:
		return False
	if not m.get("date_of_expiry") or len(m["date_of_expiry"]) != 6:
		return False
	if not m.get("nationality") or len(m["nationality"]) != 3:
		return False
	if not m.get("issuing_state") or len(m["issuing_state"]) != 3:
		return False
	surname = m.get("surname") or ""
	given = m.get("given_names") or ""
	if not surname and not given:
		return False
	return True


def extract_mrz(image: Union[Path, Image.Image]) -> Optional[Dict[str, Any]]:
	"""Extract MRZ data from an image path or PIL image. Returns dict or None."""
	print(f"Начинаем извлечение MRZ из: {image}")
	start_ts = time.monotonic()
	time_budget_s = 12.0
	
	# Предобработка изображения
	if isinstance(image, (str, Path)):
		from PIL import Image
		try:
			img = Image.open(image)
			print(f"Изображение загружено: {img.size}, режим: {img.mode}")
		except Exception as e:
			print(f"Ошибка загрузки изображения: {e}")
			return None
	else:
		img = image
		print(f"Изображение передано как PIL Image: {img.size}, режим: {img.mode}")
	
	# Конвертируем в RGB если нужно
	if img.mode != 'RGB':
		img = img.convert('RGB')
		print("Изображение конвертировано в RGB")
	
	# Подготовим набор вариаций изображения и попробуем по очереди
	def _try_read(im: Image.Image) -> Optional[Any]:
		"""Сохраняет во временный PNG и вызывает passporteye.read_mrz"""
		import tempfile, os
		with tempfile.NamedTemporaryFile(suffix='.png', delete=False) as tmp_file:
			im.save(tmp_file.name, 'PNG')
			tmp_path = tmp_file.name
		try:
			print(f"Временный файл создан: {tmp_path}")
			res = read_mrz(tmp_path)
			print(f"Результат read_mrz: {res}")
			return res
		except Exception as e:
			print(f"Ошибка при извлечении MRZ: {e}")
			return None
		finally:
			try:
				os.remove(tmp_path)
				print("Временный файл удален")
			except Exception:
				pass

	# Импорт утилит для дополнительных вариантов
	try:
		from utils import exif_autorotate, ensure_landscape, crop_bottom, split_halves, preprocess_for_mrz, rotate as util_rotate
	except Exception:
		exif_autorotate = None; ensure_landscape = None; crop_bottom = None; split_halves = None; preprocess_for_mrz = None; util_rotate = None

	variants: list[Image.Image] = []

	# 1) Оригинал
	variants.append(img)
	# 2) EXIF авто-поворот
	if exif_autorotate:
		try:
			variants.append(exif_autorotate(img))
		except Exception:
			pass
	# 3) Явные повороты (ограничим до ±90)
	for angle in (90, -90):
		try:
			variants.append(img.rotate(angle, expand=True))
		except Exception:
			pass
	# 4) Приведение к ландшафту
	if ensure_landscape:
		try:
			variants.append(ensure_landscape(img))
		except Exception:
			pass
	# 5) Предобработка (контраст/бинаризация)
	if preprocess_for_mrz:
		try:
			variants.append(preprocess_for_mrz(img))
		except Exception:
			pass
	# 6) Кроп нижней части (MRZ обычно снизу) — один вариант 0.6
	if crop_bottom:
		try:
			variants.append(crop_bottom(img, ratio_from=0.6))
		except Exception:
			pass
	# 7) Половинки (если разворот паспорта)
	if split_halves:
		try:
			for half in split_halves(img):
				variants.append(half)
		except Exception:
			pass
	# 8) Масштабирование (увеличение до высоты ~1200)
	base_set = list(variants)
	for im in base_set:
		try:
			w, h = im.size
			target_h = 1200
			if h < target_h:
				scale = target_h / h
				variants.append(im.resize((int(w*scale), int(h*scale))))
		except Exception:
			pass

	# Удалим заведомо дубликаты по размерам/объектам (простая эвристика)
	unique_variants = []
	seen_dims = set()
	for im in variants:
		try:
			key = (im.size, getattr(im, 'mode', ''))
			if key in seen_dims:
				continue
			seen_dims.add(key)
			unique_variants.append(im)
		except Exception:
			continue

	# Пробуем по очереди
	mrz = None
	for idx, im in enumerate(unique_variants):
		print(f"Пробуем вариант #{idx+1} размер={im.size} mode={im.mode}")
		if (time.monotonic() - start_ts) > time_budget_s:
			print("Превышен лимит времени на извлечение MRZ, прерываемся")
			break
		res = _try_read(im)
		if res is not None:
			mrz = res
			break

	if mrz is None:
		print("MRZ не найден")
		return None
	mrz_data = mrz.to_dict()
	result = {
		"issuing_state": clean_code3(mrz_data.get("country")) or normalize(mrz_data.get("country")),
		"mrz_document_number": clean_doc_number(mrz_data.get("number")),
		"surname": clean_name_field(mrz_data.get("surname"), keep_two=False) or normalize(mrz_data.get("surname")),
		"given_names": clean_name_field(mrz_data.get("names"), keep_two=False) or clean_name_field(mrz_data.get("given_names"), keep_two=False),
		"nationality": clean_code3(mrz_data.get("nationality")) or normalize(mrz_data.get("nationality")),
		"date_of_birth": clean_date_YYMMDD(mrz_data.get("date_of_birth")),
		"sex": normalize(mrz_data.get("sex")),
		"date_of_expiry": clean_date_YYMMDD(mrz_data.get("expiration_date")),
		"personal_number": normalize(mrz_data.get("personal_number")),
		"raw_mrz": normalize(mrz_data.get("raw_text")) or normalize(mrz_data.get("mrz")),
	}
	return result if _is_plausible(result) else None
