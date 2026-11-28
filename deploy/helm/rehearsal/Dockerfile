FROM python:3.13-slim
RUN useradd -u 1000 -m sopds && mkdir -p /sopds/tmp
COPY gunicorn /usr/local/bin/gunicorn
COPY manage.py /sopds/manage.py
RUN chmod +x /usr/local/bin/gunicorn
WORKDIR /sopds
USER 1000
