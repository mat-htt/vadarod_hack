FROM python:3.13-slim
WORKDIR /speech
RUN pip install --no-cache-dir vosk==0.3.45
ADD https://alphacephei.com/vosk/models/vosk-model-small-ru-0.22.zip /tmp/ru.zip
RUN python -m zipfile -e /tmp/ru.zip . && rm /tmp/ru.zip
COPY serve.py .
USER nobody
CMD ["python", "serve.py"]
