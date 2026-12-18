FROM python:3.13-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir --retries 5 --default-timeout 60 -r requirements.txt
COPY . .
RUN useradd -r -u 1001 grc && mkdir -p /app/media /app/staticfiles && chown -R grc /app/media /app/staticfiles
USER grc
RUN GRC_TESTING=1 python manage.py collectstatic --noinput
EXPOSE 8000
CMD ["sh", "-c", "python manage.py migrate --noinput && python manage.py load_initial_grc_data && gunicorn config.wsgi:application --bind 0.0.0.0:8000 --workers 3 --access-logfile -"]
