# Recopier les règles du labo sur un vrai OPNsense (P4, optionnel)

## Pourquoi le labo n'utilise pas OPNsense directement

OPNsense est un système complet (FreeBSD) qui tourne dans une **machine virtuelle**,
pas dans un conteneur. Or le guide demande un labo « démarrable en une commande »
avec containerlab. Le labo utilise donc un pare-feu **Linux** qui fait exactement
le même travail qu'OPNsense :

| OPNsense | Dans le labo (`containerlab/fw/`) |
|---|---|
| Interfaces VLAN | sous-interfaces `eth1.20`, `eth1.30`, `eth1.40`, `eth1.99` |
| Règles de pare-feu (onglets par interface) | `nftables.nft` (chaînes `input` et `forward`) |
| Alias | ensembles nftables (`quarantaine`, `iperf_autorise`) |
| Services > Kea DHCPv4 | `kea-dhcp4.conf` (c'est le même logiciel Kea) |
| Services > Unbound DNS | `unbound.conf` (c'est le même logiciel Unbound) |
| Services > Intrusion Detection | Suricata + `suricata/local.rules` (même logiciel) |

Kea, Unbound et Suricata sont **les mêmes logiciels** que dans OPNsense : seules les
règles de filtrage changent de syntaxe.

## Si tu dois le montrer sur un vrai OPNsense (VM)

1. **Interfaces > Other Types > VLAN** : créer les VLAN 20, 30, 40, 99 sur l'interface LAN.
   **Interfaces > Assignments** : les assigner, puis donner `10.10.X.1/24` à chacune.
2. **Firewall > Aliases** :
   - `QUARANTAINE` (type *Host(s)*, vide) — l'agent isolement y ajoutera des IP ;
   - `PASSERELLE` = 10.10.20.10, `WGSRV` = 10.10.30.2, `ADMIN` = 10.10.40.10, `SUPERV` = 10.10.30.40 ;
   - `PORTS_ADMIN` (type *Port(s)*) = 22, 3000, 8000, 8404, 9090, 9093.
3. **Firewall > Rules > Floating** (en premier) : *Block* source `QUARANTAINE`, et *Block*
   destination `QUARANTAINE`, sur toutes les interfaces, avec « Log » coché.
4. **Firewall > Rules**, une interface après l'autre (OPNsense refuse tout par défaut) :
   - VLAN20 : *Pass* UDP `PASSERELLE` → `WGSRV` port 51820 (F1) ; *Pass* UDP 53 → *This Firewall* (F6) ;
     *Pass* UDP 67 (F7) ; *Pass* UDP `PASSERELLE` → *any* port 123 (F8).
   - VLAN30 : *Pass* TCP `SUPERV` → `PASSERELLE` 9100 (F4) ; *Pass* TCP VLAN30 net → *any* 443, 587 (F5) ; DNS (F6).
   - VLAN40 : *Pass* TCP `ADMIN` → VLAN30 net `PORTS_ADMIN` (F2) ; *Pass* TCP `ADMIN` → `PASSERELLE` 22 (F3) ;
     *Pass* TCP `ADMIN` → *This Firewall* 22 (F9) ; DNS et DHCP.
   - VLAN99 : aucune règle (tout est refusé).
   - Cocher « Log » sur une dernière règle *Block any* de chaque interface pour journaliser les refus.
5. **Services > Intrusion Detection** : activer, interfaces VLAN20/30/40, onglet *Rules* →
   importer `containerlab/fw/suricata/local.rules` (ou les recopier dans une règle « custom »).
   Le fichier eve.json est dans `/var/log/suricata/eve.json` sur OPNsense.
6. **System > Access > Users** : créer un utilisateur `isolement` avec une **clé API**
   (droits : *Firewall: Alias: Edit*). Puis dans `config/isolement.env` :

```
EXECUTEUR=opnsense
OPNSENSE_URL=https://10.10.40.1
OPNSENSE_CLE=...      OPNSENSE_SECRET=...
OPNSENSE_ALIAS=QUARANTAINE
OPNSENSE_VERIFIER_TLS=0      # certificat auto-signé d'OPNsense
```

L'agent appelle alors `POST /api/firewall/alias_util/add/QUARANTAINE` pour isoler et
`.../delete/QUARANTAINE` pour lever l'isolement.
