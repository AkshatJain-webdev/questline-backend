FROM python:3.15-slim

WORKDIR /app

COPY . .
RUN pip install --no-cache-dir .

# Most container hosts pass the port to listen on in PORT.
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
