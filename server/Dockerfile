FROM python:3.13-slim

ARG PYPI_INDEX=https://pypi.tuna.tsinghua.edu.cn/simple

ENV PYTHONUNBUFFERED=1

RUN pip install --no-cache-dir -i ${PYPI_INDEX} uv==0.12.21

WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN uv export --frozen --no-dev --no-hashes --output-file /tmp/requirements.txt \
    && pip install --no-cache-dir -i ${PYPI_INDEX} -r /tmp/requirements.txt

COPY apps ./apps
COPY packages ./packages
COPY services ./services
COPY migrations ./migrations

ENV PYTHONPATH="/app"

EXPOSE 8000
CMD ["uvicorn", "apps.platform_api.main:create_app", "--factory", "--host", "0.0.0.0", "--port", "8000"]
