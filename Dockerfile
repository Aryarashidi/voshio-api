FROM python:3.12-slim
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app.py providers.py grouping.py audio_client.py speaker_review.py ./
COPY prompts ./prompts
RUN useradd --system --uid 10001 voshio && mkdir /data && chown voshio /data
USER voshio
EXPOSE 8000
CMD ["uvicorn","app:app","--host","0.0.0.0","--port","8000","--workers","1"]
