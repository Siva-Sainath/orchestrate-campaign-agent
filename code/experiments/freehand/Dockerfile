FROM python:3.12-slim
RUN apt-get update && apt-get install -y --no-install-recommends git curl ca-certificates sqlite3 && rm -rf /var/lib/apt/lists/*
RUN pip install --no-cache-dir "git+https://github.com/microsoft/FreeHand@67a9683"
ENV FREEHAND_HOME=/freehand-home
RUN mkdir -p /freehand-home /work
WORKDIR /work
ENTRYPOINT ["freehand"]
