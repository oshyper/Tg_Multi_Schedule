FROM python:3.12-slim
# MALLOC_ARENA_MAX=2: the bots use worker threads for SQLite; without this glibc keeps a big memory arena per
# thread, which makes the Railway memory graph (and bill) climb for no reason.
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    MALLOC_ARENA_MAX=2
WORKDIR /app
COPY requirements.txt .
RUN pip install -r requirements.txt
COPY . .
CMD ["python", "multi_runner.py"]
