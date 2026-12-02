FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . /app/backend
ENV PYTHONPATH=/app/backend
ENV DRYDOCK_DATA=/data
ENV DRYDOCK_PORT=12920
EXPOSE 12920
CMD ["python", "-m", "uvicorn", "main:app", "--host", "0.0.0.0", "--port", "12920", "--app-dir", "/app/backend"]