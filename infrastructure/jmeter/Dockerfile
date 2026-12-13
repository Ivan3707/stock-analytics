FROM debian:bookworm-slim
ARG JMETER_VERSION=5.6.3
ARG SHA512=5978a1a35edb5a7d428e270564ff49d2b1b257a65e17a759d259a9283fc17093e522fe46f474a043864aea6910683486340706d745fcdf3db1505fd71e689083
RUN apt-get update && apt-get install -y --no-install-recommends \
        ca-certificates curl openjdk-17-jre-headless python3 fonts-dejavu-core \
    && rm -rf /var/lib/apt/lists/* \
    && curl --fail --location --retry 2 --max-time 180 \
        "https://archive.apache.org/dist/jmeter/binaries/apache-jmeter-${JMETER_VERSION}.tgz" -o /tmp/jmeter.tgz \
    && echo "$SHA512  /tmp/jmeter.tgz" | sha512sum -c - \
    && mkdir /opt/jmeter \
    && tar -xzf /tmp/jmeter.tgz -C /opt/jmeter --strip-components=1 \
    && rm /tmp/jmeter.tgz
ENV PATH="/opt/jmeter/bin:$PATH" HEAP="-Xms64m -Xmx256m" PYTHONUNBUFFERED=1
WORKDIR /work
COPY stock-analytics.jmx check_thresholds.py run_profile.py ./
RUN mkdir results && chown 10001:10001 /work results
USER 10001:10001
CMD ["sleep", "infinity"]
