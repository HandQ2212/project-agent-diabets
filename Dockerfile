FROM python:3.11-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY backend backend
COPY artifacts/t2d_risk_5y artifacts/t2d_risk_5y
COPY artifacts/t2d_risk_3y_cn artifacts/t2d_risk_3y_cn
ENV PYTHONPATH=/app
CMD ["uvicorn", "backend.app.main:app", "--host", "0.0.0.0", "--port", "8000"]
