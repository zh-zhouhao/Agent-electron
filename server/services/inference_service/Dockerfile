FROM python:3.13-slim

ARG INSTALL_LOCAL_MODELS=0
ARG PYPI_INDEX=https://pypi.tuna.tsinghua.edu.cn/simple
ENV PYTHONUNBUFFERED=1

RUN pip install --no-cache-dir -i ${PYPI_INDEX} uv==0.12.21

WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN if [ "$INSTALL_LOCAL_MODELS" = "1" ]; then \
      uv export --frozen --no-dev --extra local-models --no-hashes --output-file /tmp/requirements.txt; \
    else \
      uv export --frozen --no-dev --no-hashes --output-file /tmp/requirements.txt; \
    fi \
    && pip install --no-cache-dir -i ${PYPI_INDEX} -r /tmp/requirements.txt

COPY apps ./apps
COPY packages ./packages
COPY services ./services
COPY migrations ./migrations

ENV PYTHONPATH="/app"

EXPOSE 8002
CMD ["uvicorn", "services.inference_service.app:create_app", "--factory", "--host", "0.0.0.0", "--port", "8002"]
