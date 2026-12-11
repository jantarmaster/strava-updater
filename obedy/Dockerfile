FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1
ENV OBEDY_CACHE_DIR=/data
ENV OBEDY_PORT=8080

WORKDIR /app

RUN addgroup --system app && adduser --system --ingroup app app

COPY obedy/requirements.txt ./obedy/requirements.txt
RUN pip install --no-cache-dir -r obedy/requirements.txt

COPY obedy ./obedy

RUN mkdir -p /data && chown -R app:app /app /data

USER app

VOLUME ["/data"]

EXPOSE 8080

CMD ["python", "-m", "obedy"]
