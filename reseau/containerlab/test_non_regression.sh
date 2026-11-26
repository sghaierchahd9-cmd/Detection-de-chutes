#!/bin/bash
# Non-regression test script for P4 firewall & VLAN segmentation

PASS=0
FAIL=0

check_result() {
    local desc="$1"
    local expected="$2" # "ALLOW" or "BLOCK"
    local actual="$3"

    if [ "$expected" == "$actual" ]; then
        echo "[PASS] $desc ($actual)"
        ((PASS++))
    else
        echo "[FAIL] $desc (Expected $expected, got $actual)"
        ((FAIL++))
    fi
}

echo "=== Running P4 Firewall & VLAN Non-Regression Tests ==="

# 1. Allowed: Gateway (VLAN 20) -> Servers (VLAN 30) on UDP 51820 (WireGuard)
sudo docker exec -d clab-projet-rizou-servers sh -c "timeout 3 nc -u -l -p 51820 >/dev/null 2>&1"
sleep 0.3
if sudo docker exec clab-projet-rizou-gateway sh -c "echo ping | nc -u -w 1 10.10.30.10 51820" 2>/dev/null; then
    check_result "Gateway -> Servers UDP 51820 (WireGuard)" "ALLOW" "ALLOW"
else
    check_result "Gateway -> Servers UDP 51820 (WireGuard)" "ALLOW" "BLOCK"
fi

# 2. Allowed: Gateway (VLAN 20) -> Servers (VLAN 30) on TCP 8883 (MQTT mTLS)
sudo docker exec -d clab-projet-rizou-servers sh -c "timeout 3 nc -l -p 8883 >/dev/null 2>&1"
sleep 0.3
if sudo docker exec clab-projet-rizou-gateway nc -z -w 2 10.10.30.10 8883 2>/dev/null; then
    check_result "Gateway -> Servers TCP 8883 (MQTT mTLS)" "ALLOW" "ALLOW"
else
    check_result "Gateway -> Servers TCP 8883 (MQTT mTLS)" "ALLOW" "BLOCK"
fi

# 3. Allowed: Admin PC (VLAN 40) -> Servers (VLAN 30)
if sudo docker exec clab-projet-rizou-admin-pc ping -c 1 -W 2 10.10.30.10 >/dev/null 2>&1; then
    check_result "Admin PC -> Servers ICMP/Admin access" "ALLOW" "ALLOW"
else
    check_result "Admin PC -> Servers ICMP/Admin access" "ALLOW" "BLOCK"
fi

# 4. Blocked: Gateway (VLAN 20) -> Servers (VLAN 30) on TCP 1883 (Unencrypted MQTT forbidden)
if sudo docker exec clab-projet-rizou-gateway nc -z -w 2 10.10.30.10 1883 2>/dev/null; then
    check_result "Gateway -> Servers TCP 1883 (Plain MQTT)" "BLOCK" "ALLOW"
else
    check_result "Gateway -> Servers TCP 1883 (Plain MQTT)" "BLOCK" "BLOCK"
fi

# 5. Blocked: Gateway (VLAN 20) -> Admin PC (VLAN 40)
if sudo docker exec clab-projet-rizou-gateway ping -c 1 -W 2 10.10.40.10 >/dev/null 2>&1; then
    check_result "Gateway -> Admin PC (Cross-VLAN forbidden)" "BLOCK" "ALLOW"
else
    check_result "Gateway -> Admin PC (Cross-VLAN forbidden)" "BLOCK" "BLOCK"
fi

# 6. Blocked: Quarantine (VLAN 99) -> Servers (VLAN 30)
if sudo docker exec clab-projet-rizou-quarantine ping -c 1 -W 2 10.10.30.10 >/dev/null 2>&1; then
    check_result "Quarantine VLAN 99 -> Servers" "BLOCK" "ALLOW"
else
    check_result "Quarantine VLAN 99 -> Servers" "BLOCK" "BLOCK"
fi

# 7. Blocked: Quarantine (VLAN 99) -> Gateway (VLAN 20)
if sudo docker exec clab-projet-rizou-quarantine ping -c 1 -W 2 10.10.20.10 >/dev/null 2>&1; then
    check_result "Quarantine VLAN 99 -> Gateway" "BLOCK" "ALLOW"
else
    check_result "Quarantine VLAN 99 -> Gateway" "BLOCK" "BLOCK"
fi

echo "=== Results: $PASS passed, $FAIL failed ==="
[ "$FAIL" -eq 0 ]