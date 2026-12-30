FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    TZ=Asia/Taipei \
    WEB_GUI_HOST=0.0.0.0 \
    WEB_GUI_PORT=8502

WORKDIR /app

COPY requirements-web.txt .
RUN pip install --no-cache-dir -r requirements-web.txt

COPY daily_job.py web_server.py ./
COPY src ./src
COPY web ./web
COPY data/*.example.csv ./data/

RUN mkdir -p /app/data/garmin_data /app/data/android_data /app/logs /root/.garminconnect

EXPOSE 8502

CMD ["python", "web_server.py"]
