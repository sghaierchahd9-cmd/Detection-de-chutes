# Image unique utilisée par tous les nœuds réseau (P4 + P5).
# Une seule image = un seul "docker build" et les mêmes outils partout.
#   docker build -t gl3/reseau-node:1.0 reseau/images/node
FROM ubuntu:24.04

ENV DEBIAN_FRONTEND=noninteractive
ARG UBUNTU_MIRROR=mirrors.edge.kernel.org/ubuntu
RUN sed -i \
      -e "s|http://archive.ubuntu.com/ubuntu/|http://${UBUNTU_MIRROR}/|g" \
      -e "s|http://security.ubuntu.com/ubuntu/|http://${UBUNTU_MIRROR}/|g" \
      /etc/apt/sources.list.d/ubuntu.sources \
    && apt-get update && apt-get install -y --no-install-recommends ca-certificates \
    && sed -i "s|http://${UBUNTU_MIRROR}/|https://${UBUNTU_MIRROR}/|g" \
      /etc/apt/sources.list.d/ubuntu.sources \
    && apt-get update && apt-get install -y --no-install-recommends \
        iproute2 iputils-ping nftables tcpdump nmap netcat-openbsd dnsutils curl procps \
        wireguard-tools iperf3 \
        mosquitto mosquitto-clients haproxy keepalived \
        kea-dhcp4-server unbound dns-root-data suricata udhcpc \
        python3 python3-pip openssl \
    && rm -rf /var/lib/apt/lists/*

RUN pip3 install --no-cache-dir --break-system-packages paho-mqtt==2.1.0 prometheus_client==0.20.0

# Le conteneur reste en vie ; chaque nœud lance son script via "cmd" (containerlab)
# ou "command" (docker compose).
CMD ["sleep", "infinity"]
