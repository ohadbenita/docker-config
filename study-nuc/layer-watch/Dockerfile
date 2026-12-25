FROM python:3.12-slim
WORKDIR /app
RUN pip install --no-cache-dir av==16.1.0 numpy==2.2.6
COPY watch.py .
CMD ["python", "-B", "-u", "watch.py"]
