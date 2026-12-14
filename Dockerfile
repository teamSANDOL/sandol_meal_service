FROM tiangolo/uvicorn-gunicorn-fastapi:python3.11

WORKDIR /app

RUN apt-get update && apt-get install -y postgresql-client

COPY requirements.txt /app/
RUN pip install --no-cache-dir -r /app/requirements.txt

COPY . /app

EXPOSE 80

ENTRYPOINT ["bash", "-c", "\
    alembic upgrade head && \
    exec uvicorn main:app --host 0.0.0.0 --port 80 \
    "]