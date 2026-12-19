FROM python:3.11-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app ./app
RUN useradd --create-home --uid 10001 botuser && mkdir -p /var/data && chown -R botuser:botuser /app /var/data
USER botuser
CMD ["python", "-m", "app.main"]
