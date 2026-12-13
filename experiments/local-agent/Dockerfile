FROM ubuntu:24.04
RUN apt-get update && apt-get install -y --no-install-recommends python3 python3-venv ca-certificates && rm -rf /var/lib/apt/lists/*
RUN python3 -m venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH" PYTHONDONTWRITEBYTECODE=1
RUN pip install --no-cache-dir torch==2.8.0 --index-url https://download.pytorch.org/whl/cpu
RUN pip install --no-cache-dir transformers==4.57.3
COPY cml-source /opt/cml-source
COPY ttrace-source /opt/ttrace-source
COPY tools/requirements.txt /opt/requirements.txt
RUN pip install --no-cache-dir -r /opt/requirements.txt /opt/cml-source /opt/ttrace-source
RUN python -c "from huggingface_hub import snapshot_download; snapshot_download('HuggingFaceTB/SmolLM2-135M-Instruct',revision='12fd25f77366fa6b3b4b768ec3050bf629380bac',local_dir='/opt/model',allow_patterns=['config.json','generation_config.json','tokenizer.json','tokenizer_config.json','special_tokens_map.json','merges.txt','vocab.json','model.safetensors'])"
COPY sdp-cli /opt/sdp-cli
COPY tools /app/tools
COPY interfaces /app/interfaces
COPY policy /app/policy
COPY examples /app/examples
WORKDIR /app
ENV HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 HF_HUB_DISABLE_TELEMETRY=1 HOME=/tmp
USER 65534:65534
ENTRYPOINT ["python", "-m", "tools.local_agent_pilot"]
