FROM alpine:3.24
RUN apk add --no-cache dnsmasq
ENTRYPOINT ["/usr/sbin/dnsmasq","-k","-C","/pxe.conf"]
