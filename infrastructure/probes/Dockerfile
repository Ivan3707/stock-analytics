FROM alpine:3.23.3 AS probe
RUN apk add --no-cache busybox-static && /bin/busybox.static --list | grep -qx wget

FROM grafana/loki:3.6.3 AS loki
COPY --from=probe /bin/busybox.static /busybox

FROM grafana/alloy:v1.12.2 AS alloy
COPY --from=probe /bin/busybox.static /busybox
