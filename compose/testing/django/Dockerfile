FROM python:3.12.2-slim-bookworm

ENV PYTHONUNBUFFERED 1
ENV PYTHONDONTWRITEBYTECODE 1
ENV PIP_DEFAULT_TIMEOUT 120
ENV PIP_RETRIES 10

RUN apt-get -o Acquire::Check-Valid-Until=false update \
  # dependencies for building Python packages
  && apt-get install -y build-essential \
  # psycopg2 dependencies
  && apt-get install -y libpq-dev \
  # Translations dependencies
  && apt-get install -y gettext \
  # Git dependencies
  && apt-get install -y git \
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

# Requirements are installed here to ensure they will be cached.
COPY ./requirements /requirements
RUN pip install --no-cache-dir --progress-bar off -r /requirements/local.txt

# Install pre-commit for code formatting
RUN pip install --no-cache-dir --progress-bar off pre-commit

COPY ./compose/production/django/entrypoint /entrypoint
RUN sed -i 's/\r$//g' /entrypoint
RUN chmod +x /entrypoint

COPY ./compose/local/django/start /start
RUN sed -i 's/\r$//g' /start
RUN chmod +x /start

WORKDIR /app

ENTRYPOINT ["/entrypoint"]
