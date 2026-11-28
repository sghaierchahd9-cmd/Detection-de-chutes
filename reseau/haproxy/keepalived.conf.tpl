# Keepalived (P5) — l'adresse IP virtuelle (VIP) du broker.
# Les deux HAProxy se surveillent (VRRP). Celui qui a la plus haute priorité
# ET un HAProxy qui répond porte la VIP. S'il tombe, l'autre la prend.
global_defs {
    router_id @ROLE@
    enable_script_security
    script_user root
    vrrp_garp_master_refresh 5
}

# Test toutes les secondes : HAProxy répond-il sur sa page de stats ?
vrrp_script verifier_haproxy {
    script "/usr/bin/nc -z -w 1 127.0.0.1 8404"
    interval 1
    fall 2
    rise 2
}

vrrp_instance VIP_BROKER {
    state @ETAT@
    interface @IFACE@
    virtual_router_id 30
    priority @PRIORITE@
    advert_int 1
    # Unicast : plus fiable que le multicast dans Docker
    unicast_src_ip @MON_IP@
    unicast_peer {
        @PAIR_IP@
    }
    authentication {
        auth_type PASS
        auth_pass gl3vrrp
    }
    virtual_ipaddress {
        @VIP@/24 dev @IFACE@
    }
    track_script {
        verifier_haproxy
    }
}
