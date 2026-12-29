FROM node:22-alpine AS frontend
WORKDIR /build/frontend
COPY frontend/package.json ./
RUN npm install --no-audit --no-fund
COPY frontend/ ./
ENV NEXT_TELEMETRY_DISABLED=1
RUN npm run build && test -f out/index.html

FROM python:3.12-slim AS runtime
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PORT=10000
WORKDIR /app
COPY backend/requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt && groupadd -g 10001 devrely && useradd -u 10001 -g devrely -M devrely
COPY --chown=10001:10001 backend/app /app/app
COPY --chown=10001:10001 backend/demo_sample /app/demo_sample
COPY --from=frontend --chown=10001:10001 /build/frontend/out /app/public
USER 10001:10001
EXPOSE 10000
CMD ["sh", "-c", "exec uvicorn app.cloud:app --host 0.0.0.0 --port ${PORT:-10000}"]
