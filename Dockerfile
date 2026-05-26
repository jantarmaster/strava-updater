FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1
ENV DB_PATH=/data/strava_auto.sqlite3

WORKDIR /app

RUN addgroup --system app && adduser --system --ingroup app app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY config.py strava_auto.py ./

RUN mkdir -p /data && chown -R app:app /app /data

USER app

VOLUME ["/data"]

CMD ["python", "strava_auto.py"]
