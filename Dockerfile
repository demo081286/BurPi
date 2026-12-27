# BurPi as a container. How to run it: docs/docker.md
FROM python:3.12-slim-trixie AS wheels
RUN apt-get update && apt-get install -y --no-install-recommends gcc libc6-dev
# The GPIO and SPI libraries that Raspberry Pi OS ships. spidev has no ready-made wheels.
RUN pip wheel --no-cache-dir -w /wheels gpiozero==2.0.1.post3 lgpio==0.2.2.0 spidev==3.8

FROM python:3.12-slim-trixie
COPY --from=wheels /wheels /wheels
RUN pip install --no-cache-dir --no-index /wheels/*.whl && rm -r /wheels \
    && python -c "import gpiozero, lgpio, spidev" \
    && apt-get update && apt-get install -y --no-install-recommends tzdata \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY LICENSE ./
COPY burpi ./burpi
COPY web ./web
COPY recipes ./recipes
COPY config ./config

# LG_WD: lgpio makes its notification pipes there. BURPI_NETWORK: the host owns the network.
ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    GPIOZERO_PIN_FACTORY=lgpio \
    LG_WD=/tmp \
    BURPI_CONTAINER=1 \
    BURPI_NETWORK=off
VOLUME /data
EXPOSE 8080
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s CMD ["python", "-m", "burpi.container", "--healthcheck"]
ENTRYPOINT ["python", "-m", "burpi.container"]
