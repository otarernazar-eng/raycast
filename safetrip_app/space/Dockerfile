# Hugging Face Space (SDK: docker). Собирается из каталога, который делает tools/deploy_space.py.
FROM python:3.11-slim

ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 \
    SAFETRIP_HOST=0.0.0.0 SAFETRIP_PORT=7860 \
    SAFETRIP_DATA_DIR=/app/safetrip_app/data

RUN useradd -m -u 1000 user
WORKDIR /app

COPY safetrip_app/requirements.txt safetrip_app/requirements.txt
RUN pip install --no-cache-dir -r safetrip_app/requirements.txt

COPY --chown=user:user safetrip_app ./safetrip_app
COPY --chown=user:user esp32_cam_usb ./esp32_cam_usb
RUN mkdir -p safetrip_app/data/local safetrip_app/out && chown -R user:user /app

USER user
WORKDIR /app/safetrip_app

# Веса Gemma-3-270M (~308 МБ): если не скачались, помощник работает по базе знаний без модели.
RUN python tools/download_slm.py || echo "SLM не скачана: режим базы знаний"

# Данные 3D для главных мест (необязательно): при ошибке сборка не падает, 3D покажет упрощённую карту.
RUN timeout 900 python static/3d/tools/fetch_region.py --only bozzhyra sherkala tuzbair || echo "3D-регион не скачан"

EXPOSE 7860
CMD ["python", "main.py"]
