FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app
COPY pyproject.toml README.md ./
COPY mach ./mach
COPY mach_seguridad ./mach_seguridad
COPY main.py ./
COPY migrations ./migrations
COPY alembic.ini ./
RUN pip install ".[postgres]"

# El token y la base de datos se configuran como variables de entorno del hosting.
CMD ["python", "main.py"]
