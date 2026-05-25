FROM python:3.12-slim

WORKDIR /app

# PYTHONPATH 讓 scripts/ 底下能直接 import src.*
# PYTHONUNBUFFERED 讓 docker logs 即時顯示，不被 stdout buffer 卡住
ENV PYTHONPATH=/app \
    PYTHONUNBUFFERED=1

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

CMD ["python", "-m", "src.scheduler"]
