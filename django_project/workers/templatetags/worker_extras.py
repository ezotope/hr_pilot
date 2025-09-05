from django import template

register = template.Library()

@register.filter
def mrz_date(s: str, kind: str = 'dob') -> str:
	if not s or len(s) < 6:
		return ''
	try:
		yy = int(s[0:2]); mm = int(s[2:4]); dd = int(s[4:6])
		from datetime import datetime
		cur_yy = datetime.now().year % 100
		if kind == 'dob':
			year = 1900 + yy if yy > cur_yy else 2000 + yy
		else:
			year = 2000 + yy
		return f"{dd:02d}.{mm:02d}.{year:04d}"
	except Exception:
		return ''

