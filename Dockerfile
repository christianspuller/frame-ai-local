FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1

WORKDIR /app

COPY requirements.txt .
RUN python -m pip install --no-cache-dir -r requirements.txt \
    && groupadd --system frameai \
    && useradd --system --gid frameai frameai \
    && install -d -o frameai -g frameai /data

COPY bilderrahmen.py favicon.png PoiretOne-Regular.ttf PoiretOne-OFL.txt ./

USER frameai

EXPOSE 8765
CMD ["python", "bilderrahmen.py", "/photos", "--host", "0.0.0.0"]
