FROM python:3.11-slim
RUN pip install --no-cache-dir "psycopg[binary]==3.2.3"
COPY server.py /server.py
USER nobody
CMD ["python", "-u", "/server.py"]
