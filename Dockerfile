# 1. Build the page
FROM node:20-alpine AS page
WORKDIR /src/web
COPY web/package*.json ./
RUN npm ci --no-audit --no-fund
COPY web/ ./
RUN npm run build

# 2. Only what is needed to run
FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
COPY agent5g/ agent5g/
COPY --from=page /src/agent5g/page agent5g/page/
RUN useradd --uid 1000 agent && mkdir /data && chown agent /data
USER agent
ENV PYTHONUNBUFFERED=1 AGENT_HOST=0.0.0.0 AGENT_DIARY=/data/diary.db AGENT_LOCALHOST=host.docker.internal
EXPOSE 8500
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s CMD ["python", "-c", "import urllib.request as u; u.urlopen('http://localhost:8500/api/status', timeout=4)"]
CMD ["python", "-m", "agent5g.main"]
