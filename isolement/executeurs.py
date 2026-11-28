"""Exécuteurs d'isolement (P4) : la partie qui agit vraiment sur le réseau.

Trois façons d'isoler, choisies par la variable EXECUTEUR :
  dryrun   : n'agit pas, note seulement (tests sans labo, utile à P3)
  local    : lance nft / bridge sur la machine où tourne l'agent
  docker   : lance nft / bridge DANS les conteneurs du labo containerlab
             (via le socket Docker monté dans le conteneur de l'agent)
  opnsense : appelle l'API REST d'un vrai pare-feu OPNsense (alias QUARANTAINE)

Isoler = 2 actions :
  1. ajouter l'IP dans l'ensemble nftables "quarantaine" du pare-feu
     (tout paquet venant de / allant vers cette IP est jeté) ;
  2. si on connaît le port du switch : basculer ce port dans le VLAN 99.
"""
import base64
import http.client
import json
import os
import socket
import ssl
import struct
import subprocess
import urllib.request

NFT_SET = ("inet", "gl3", "quarantaine")
VLAN_QUARANTAINE = 99


class ErreurExecution(Exception):
    pass


# ----------------------------------------------------------------- lanceurs
class LanceurLocal:
    """Exécute la commande sur cette machine."""

    def run(self, cible, cmd):
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=10)
        return r.returncode, (r.stdout + r.stderr).strip()


class _UnixHTTPConnection(http.client.HTTPConnection):
    def __init__(self, path):
        super().__init__("localhost")
        self.path_sock = path

    def connect(self):
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.settimeout(15)
        self.sock.connect(self.path_sock)


class LanceurDocker:
    """Exécute la commande dans un conteneur (équivalent de `docker exec`),
    en parlant directement à l'API Docker par /var/run/docker.sock."""

    def __init__(self, conteneurs, socket_path="/var/run/docker.sock"):
        self.conteneurs = conteneurs          # {"fw": "clab-gl3-fw", "sw": "clab-gl3-sw"}
        self.socket_path = socket_path

    def _req(self, method, url, body=None):
        c = _UnixHTTPConnection(self.socket_path)
        c.request(method, url, body=json.dumps(body) if body is not None else None,
                  headers={"Content-Type": "application/json"})
        r = c.getresponse()
        data = r.read()
        c.close()
        if r.status >= 400:
            raise ErreurExecution(f"API Docker {url} -> {r.status} {data[:200]!r}")
        return data

    @staticmethod
    def _demultiplexer(flux):
        """La sortie de docker exec est découpée en trames [type,0,0,0,taille(4)]+données."""
        out, i = b"", 0
        while i + 8 <= len(flux):
            taille = struct.unpack(">I", flux[i + 4:i + 8])[0]
            out += flux[i + 8:i + 8 + taille]
            i += 8 + taille
        return out.decode(errors="replace").strip()

    def run(self, cible, cmd):
        nom = self.conteneurs.get(cible)
        if not nom:
            raise ErreurExecution(f"conteneur inconnu pour {cible}")
        ex = json.loads(self._req("POST", f"/containers/{nom}/exec",
                                  {"Cmd": cmd, "AttachStdout": True, "AttachStderr": True}))
        sortie = self._req("POST", f"/exec/{ex['Id']}/start", {"Detach": False, "Tty": False})
        code = json.loads(self._req("GET", f"/exec/{ex['Id']}/json"))["ExitCode"]
        return code, self._demultiplexer(sortie)


# --------------------------------------------------------------- exécuteurs
class ExecuteurDryRun:
    nom = "dryrun"

    def __init__(self):
        self.isoles = set()

    def isoler(self, ip, port=None, vlan=None):
        self.isoles.add(ip)
        return f"[dryrun] {ip} serait isolée" + (f" (port {port} -> VLAN 99)" if port else "")

    def lever(self, ip, port=None, vlan=None):
        self.isoles.discard(ip)
        return f"[dryrun] {ip} serait libérée"

    def lister(self):
        return set(self.isoles)

    def sante(self):
        return True


class ExecuteurNftables:
    """Pare-feu Linux du labo (nftables) + switch Linux (bridge VLAN)."""
    nom = "nftables"

    def __init__(self, lanceur):
        self.l = lanceur

    def _nft(self, *args):
        code, out = self.l.run("fw", ["nft", *args])
        return code, out

    def isoler(self, ip, port=None, vlan=None):
        fam, table, s = NFT_SET
        code, out = self._nft("add", "element", fam, table, s, "{", ip, "}")
        if code != 0:
            raise ErreurExecution(f"nft add : {out}")
        detail = f"{ip} ajoutée à la quarantaine du pare-feu"
        if port and vlan:
            self._deplacer_port(port, vlan, VLAN_QUARANTAINE)
            detail += f" ; port {port} : VLAN {vlan} -> {VLAN_QUARANTAINE}"
        return detail

    def lever(self, ip, port=None, vlan=None):
        fam, table, s = NFT_SET
        code, out = self._nft("delete", "element", fam, table, s, "{", ip, "}")
        if code != 0:
            if "No such file" in out or "does not exist" in out:
                # Une entrée absente est idempotente, mais un set absent signifie
                # que le pare-feu n'est pas prêt : ne pas annoncer une libération.
                code_set, out_set = self._nft("-j", "list", "set", fam, table, s)
                if code_set != 0:
                    raise ErreurExecution(f"nft set quarantaine absent : {out_set or out}")
            else:
                raise ErreurExecution(f"nft delete : {out}")
        detail = f"{ip} retirée de la quarantaine"
        if port and vlan:
            self._deplacer_port(port, VLAN_QUARANTAINE, vlan)
            detail += f" ; port {port} : VLAN {VLAN_QUARANTAINE} -> {vlan}"
        return detail

    def _deplacer_port(self, port, de, vers):
        self.l.run("sw", ["bridge", "vlan", "del", "dev", port, "vid", str(de)])
        code, out = self.l.run("sw", ["bridge", "vlan", "add", "dev", port, "vid", str(vers),
                                      "pvid", "untagged"])
        if code != 0:
            raise ErreurExecution(f"bridge vlan : {out}")

    def lister(self):
        fam, table, s = NFT_SET
        code, out = self._nft("-j", "list", "set", fam, table, s)
        if code != 0:
            raise ErreurExecution(out)
        for obj in json.loads(out)["nftables"]:
            if "set" in obj:
                return {e if isinstance(e, str) else str(e) for e in obj["set"].get("elem", [])}
        return set()

    def sante(self):
        try:
            self.lister()
            return True
        except Exception:
            return False


class ExecuteurOPNsense:
    """Vrai OPNsense : on ajoute l'IP dans l'alias QUARANTAINE.
    Dans OPNsense, une règle (créée une fois à la main) bloque tout ce qui vient
    de / va vers cet alias. Voir reseau/opnsense/README_opnsense.md."""
    nom = "opnsense"

    def __init__(self, url, cle, secret, alias="QUARANTAINE", ca=None, verifier_tls=True):
        self.url = url.rstrip("/")
        self.alias = alias
        self.auth = "Basic " + base64.b64encode(f"{cle}:{secret}".encode()).decode()
        self.ctx = ssl.create_default_context(cafile=ca) if verifier_tls else ssl._create_unverified_context()

    def _api(self, chemin, corps=None):
        req = urllib.request.Request(
            f"{self.url}/api/{chemin}",
            data=json.dumps(corps).encode() if corps is not None else None,
            headers={"Authorization": self.auth, "Content-Type": "application/json"},
            method="POST" if corps is not None else "GET")
        with urllib.request.urlopen(req, context=self.ctx, timeout=10) as r:
            return json.loads(r.read() or b"{}")

    def isoler(self, ip, port=None, vlan=None):
        rep = self._api(f"firewall/alias_util/add/{self.alias}", {"address": ip})
        if rep.get("status") not in ("done", "ok"):
            raise ErreurExecution(f"OPNsense : {rep}")
        return f"{ip} ajoutée à l'alias {self.alias}"

    def lever(self, ip, port=None, vlan=None):
        self._api(f"firewall/alias_util/delete/{self.alias}", {"address": ip})
        return f"{ip} retirée de l'alias {self.alias}"

    def lister(self):
        rep = self._api(f"firewall/alias_util/list/{self.alias}")
        return {r.get("ip") for r in rep.get("rows", [])}

    def sante(self):
        try:
            self.lister()
            return True
        except Exception:
            return False


def creer_executeur():
    """Choisit l'exécuteur selon les variables d'environnement."""
    choix = os.getenv("EXECUTEUR", "dryrun")
    if choix == "dryrun":
        return ExecuteurDryRun()
    if choix == "local":
        return ExecuteurNftables(LanceurLocal())
    if choix == "docker":
        return ExecuteurNftables(LanceurDocker({
            "fw": os.getenv("FW_CONTENEUR", "clab-gl3-fw"),
            "sw": os.getenv("SW_CONTENEUR", "clab-gl3-sw"),
        }))
    if choix == "opnsense":
        return ExecuteurOPNsense(
            os.environ["OPNSENSE_URL"], os.environ["OPNSENSE_CLE"], os.environ["OPNSENSE_SECRET"],
            alias=os.getenv("OPNSENSE_ALIAS", "QUARANTAINE"),
            ca=os.getenv("OPNSENSE_CA") or None,
            verifier_tls=os.getenv("OPNSENSE_VERIFIER_TLS", "1") == "1")
    raise ValueError(f"EXECUTEUR inconnu : {choix}")
