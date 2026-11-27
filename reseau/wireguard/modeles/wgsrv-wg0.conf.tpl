# Tunnel WireGuard — bout SERVEURS (10.10.30.2)  [généré, ne pas commiter]
[Interface]
Address = 10.10.100.2/30
PrivateKey = @SRV_PRIV@
ListenPort = 51820
MTU = 1420

[Peer]
# Passerelle de la chambre 12 (pas d'Endpoint : on attend qu'elle appelle)
PublicKey = @EDGE_PUB@
PresharedKey = @PSK@
AllowedIPs = 10.10.100.1/32
