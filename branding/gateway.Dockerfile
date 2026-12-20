ARG DEERFLOW_GATEWAY_IMAGE=deer-flow-dev-gateway:latest
FROM ${DEERFLOW_GATEWAY_IMAGE}

USER root

COPY branding /opt/litflow/branding
COPY branding/skills /app/skills
COPY extensions/deerflow-extension-literature /opt/litflow/extension

RUN /app/backend/.venv/bin/python /opt/litflow/branding/brand_backend.py /app/backend \
    && /app/backend/.venv/bin/python /opt/litflow/branding/brand_skills.py /app/skills \
    && uv pip install --python /app/backend/.venv/bin/python --no-deps --reinstall /opt/litflow/extension \
    && find /app/backend /app/skills -type d -name __pycache__ -prune -exec rm -rf {} + \
    && chmod +x /opt/litflow/branding/entrypoint_gateway.sh

ENTRYPOINT ["/opt/litflow/branding/entrypoint_gateway.sh"]
CMD ["sh", "-c", "cd /app/backend && PYTHONPATH=. exec .venv/bin/python -m uvicorn app.gateway.app:app --host 0.0.0.0 --port 8001"]
