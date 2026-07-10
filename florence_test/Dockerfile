# Florence-2 grounding service — CPU build.
# Build from the PROJECT ROOT:
#   az acr build -t florence:latest -f florence_test/Dockerfile .
FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    HOST=0.0.0.0 \
    PORT=8900 \
    HF_HOME=/models

WORKDIR /app

# CPU build of torch (no CUDA). Swap to a CUDA wheel + GPU base for the GPU variant.
RUN pip install --no-cache-dir torch==2.4.1 --index-url https://download.pytorch.org/whl/cpu

COPY florence_test/requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir -r /app/requirements.txt

# Bake the model weights + custom code into the image so a cold start doesn't
# re-download ~1.5GB. snapshot_download only fetches files (no model load), so the
# build agent doesn't need to hold the model in RAM.
RUN python -c "from huggingface_hub import snapshot_download; snapshot_download('microsoft/Florence-2-large-ft')"

COPY florence_test/florence_server.py /app/florence_server.py

EXPOSE 8900
CMD ["python", "florence_server.py"]
