#!/bin/bash
# Usage: ./isolate.sh <isoler|lever> <port_switch> <vlan_origine> <ip_equipement>
# Example: ./isolate.sh isoler eth1 20 10.10.20.10

ACTION=$1
PORT=$2
ORIG_VLAN=$3
IP=$4

if [ "$ACTION" == "isoler" ]; then
    echo "[!] Isolating $IP on switch port $PORT -> moving to VLAN 99 (Quarantine)..."
    sudo docker exec clab-projet-rizou-switch bridge vlan del dev $PORT vid $ORIG_VLAN
    sudo docker exec clab-projet-rizou-switch bridge vlan add dev $PORT vid 99 pvid untagged
    sudo docker exec clab-projet-rizou-firewall iptables -I FORWARD 1 -s $IP -j DROP
    sudo docker exec clab-projet-rizou-firewall iptables -I FORWARD 1 -d $IP -j DROP
    echo "[OK] Device $IP is now quarantined in VLAN 99."

elif [ "$ACTION" == "lever" ]; then
    echo "[+] Lifting isolation for $IP on port $PORT -> restoring VLAN $ORIG_VLAN..."
    sudo docker exec clab-projet-rizou-switch bridge vlan del dev $PORT vid 99
    sudo docker exec clab-projet-rizou-switch bridge vlan add dev $PORT vid $ORIG_VLAN pvid untagged
    sudo docker exec clab-projet-rizou-firewall iptables -D FORWARD -s $IP -j DROP 2>/dev/null
    sudo docker exec clab-projet-rizou-firewall iptables -D FORWARD -d $IP -j DROP 2>/dev/null
    echo "[OK] Device $IP restored to VLAN $ORIG_VLAN."
else
    echo "Usage: $0 <isoler|lever> <port_switch> <vlan_origine> <ip_equipement>"
    exit 1
fi
