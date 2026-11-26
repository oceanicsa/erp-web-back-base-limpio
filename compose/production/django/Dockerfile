
FROM python:3.12.2-slim-bookworm

ENV PYTHONUNBUFFERED 1

RUN apt-get -o Acquire::Check-Valid-Until=false update \
  # dependencies for building Python packages
  && apt-get install -y build-essential \
  # psycopg2 dependencies
  && apt-get install -y libpq-dev \
  # Translations dependencies
  && apt-get install -y gettext \
  # WeasyPrint dependencies for PDF generation
  && apt-get install -y \
    libpango-1.0-0 \
    libpangoft2-1.0-0 \
    libharfbuzz0b \
    libfribidi0 \
    libgdk-pixbuf2.0-0 \
    libcairo2 \
    libglib2.0-0 \
  # python-escpos USB dependencies for thermal printer
  && apt-get install -y \
    libusb-1.0-0 \
    libusb-1.0-0-dev \
  # cleaning up unused files
  && apt-get purge -y --auto-remove -o APT::AutoRemove::RecommendsImportant=false \
  && rm -rf /var/lib/apt/lists/*

RUN addgroup --system django \
    && adduser --system --ingroup django django

# Requirements are installed here to ensure they will be cached.
COPY ./requirements /requirements
RUN pip install --no-cache-dir -r /requirements/production.txt \
    && rm -rf /requirements

RUN mkdir -p /app/staticfiles /app/media

# CMD ["gunicorn", "config.wsgi:application", "--bind", "0.0.0.0:8000"]

COPY ./compose/production/django/entrypoint /entrypoint
RUN sed -i 's/\r$//g' /entrypoint
RUN chmod +x /entrypoint
RUN chown django /entrypoint

RUN chown django:django /app/staticfiles

COPY ./compose/production/django/start /start
RUN sed -i 's/\r$//g' /start
RUN chmod +x /start
RUN chown django /start
COPY --chown=django:django . /app

RUN echo "" > /app/access.log
RUN echo "" > /app/error.log
RUN chown django:django /app/access.log
RUN chown django:django /app/error.log

USER django

WORKDIR /app

ENTRYPOINT ["/entrypoint"]
