FROM python:3.12-slim-bookworm

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

# Unprivileged user; /data is the only place the app writes.
RUN useradd --uid 1000 --create-home amail \
    && mkdir /data && chown amail:amail /data

WORKDIR /app
COPY requirements.txt .
# Ready-made builds only: nothing is compiled, so no build tools end up in the image.
RUN pip install --no-cache-dir --only-binary=:all: -r requirements.txt

COPY amail ./amail

USER amail
CMD ["python", "-m", "amail", "bot"]
