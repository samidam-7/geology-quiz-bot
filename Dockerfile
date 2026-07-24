FROM python:3.13-slim

WORKDIR /app

# نسخ ملفات المتطلبات أولاً
COPY requirements.txt .

# تثبيت المكتبات
RUN pip install --no-cache-dir -r requirements.txt

# نسخ ملفات البوت
COPY bot.py database.py main.py ./

# تشغيل البوت
CMD ["python", "main.py"]
