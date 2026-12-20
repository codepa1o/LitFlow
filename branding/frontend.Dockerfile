ARG DEERFLOW_FRONTEND_IMAGE=deer-flow-dev-frontend:latest
FROM ${DEERFLOW_FRONTEND_IMAGE}

COPY branding /opt/litflow/branding

WORKDIR /app/frontend
ENV NEXT_TELEMETRY_DISABLED=1

RUN node /opt/litflow/branding/brand_frontend.mjs /app/frontend /opt/litflow/branding/overrides \
    && rm -rf /app/frontend/.next \
    && SKIP_ENV_VALIDATION=1 pnpm build

CMD ["pnpm", "start"]
