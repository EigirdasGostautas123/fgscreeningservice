FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
ENV PORT=8070
ENV CHECK_TIMEOUT_SECONDS=30
EXPOSE 8070
CMD ["python", "app.py"]
