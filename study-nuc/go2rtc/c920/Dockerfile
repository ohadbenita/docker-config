FROM alexxit/go2rtc:1.11.0-slim@sha256:ece8ebaebec1b4817ee56a0235736ad0ed748ba694454939f2f503d89ca1235a AS rtc
FROM debian:trixie-slim
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg v4l-utils && rm -rf /var/lib/apt/lists/*
COPY --from=rtc /usr/local/bin/go2rtc /usr/local/bin/go2rtc
COPY go2rtc.yaml /go2rtc.yaml
CMD ["go2rtc", "-config", "/go2rtc.yaml"]
