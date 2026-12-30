FROM python:3.12-slim

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

ENV PORT=5001

EXPOSE 5001

ENV HOST=0.0.0.0
ENV SERVERVISTA_REQUIRE_AUTH=1

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD python -c "import os, urllib.request; urllib.request.urlopen('http://127.0.0.1:' + os.environ.get('PORT', '5001') + '/api/health', timeout=3).close()"

CMD ["python", "serve.py"]
