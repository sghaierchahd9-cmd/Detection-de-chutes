# Tunnel WireGuard — bout PASSERELLE (chambre 12)  [généré, ne pas commiter]
[Interface]
Address = 10.10.100.1/30
PrivateKey = @EDGE_PRIV@
ListenPort = 51820
MTU = 1420

[Peer]
# Serveur WireGuard (VLAN 30)
PublicKey = @SRV_PUB@
PresharedKey = @PSK@
Endpoint = @SRV_ENDPOINT@:51820
# Ce qui part dans le tunnel : l'autre bout + la VIP du broker. Rien d'autre.
AllowedIPs = @EDGE_ALLOWED@
PersistentKeepalive = 15
