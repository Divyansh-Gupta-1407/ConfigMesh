# Build from the repository root, because the Order Service needs the SDK:
#   docker build -f demo/Dockerfile --target order-service .

FROM python:3.14.11-slim-trixie AS sdk
RUN apt-get update \
    && apt-get install -y --no-install-recommends cmake g++ libcurl4-openssl-dev make \
    && rm -rf /var/lib/apt/lists/*
COPY sdk /build/sdk
# One compiler at a time, because each needs several hundred megabytes of memory.
RUN CMAKE_BUILD_PARALLEL_LEVEL=1 pip wheel --no-cache-dir --no-deps -w /wheels /build/sdk/python

FROM python:3.14.11-slim-trixie AS service
ENV PYTHONUNBUFFERED=1
WORKDIR /srv
COPY demo/requirements.txt .
RUN pip install --no-cache-dir --root-user-action=ignore -r requirements.txt
# The only places where the services may write. Volumes take over the owner.
RUN mkdir -p /var/lib/demo-key /var/lib/order-service \
    && chown 10001 /var/lib/demo-key /var/lib/order-service
COPY demo/ .
USER 10001:10001
EXPOSE 8000

FROM service AS order-service
USER root
RUN apt-get update \
    && apt-get install -y --no-install-recommends libcurl4t64 ca-certificates \
    && rm -rf /var/lib/apt/lists/*
COPY --from=sdk /wheels /tmp/wheels
RUN pip install --no-cache-dir --root-user-action=ignore /tmp/wheels/*.whl && rm -r /tmp/wheels
USER 10001:10001
