# Cora Gradio UI + orchestrator + tools (imports mcp_server/server.py).
# Build from the PROJECT ROOT (it needs ui/, mcp_server/ and agent/):
#   az acr build -t cora-ui:latest -f ui/Dockerfile .
FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    GRADIO_ANALYTICS_ENABLED=False \
    GRADIO_SERVER_NAME=0.0.0.0 \
    GRADIO_SERVER_PORT=7860

# DejaVu font so the baked legend renders (PIL falls back to it).
RUN apt-get update && apt-get install -y --no-install-recommends fonts-dejavu-core \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY ui/requirements.txt /app/ui/requirements.txt
RUN pip install --no-cache-dir -r /app/ui/requirements.txt

COPY ui /app/ui
COPY mcp_server /app/mcp_server
COPY agent/system_prompt.md /app/agent/system_prompt.md

WORKDIR /app/ui
EXPOSE 7860
CMD ["python", "app.py"]
