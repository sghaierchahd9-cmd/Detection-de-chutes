"""Generate the P7 status and handoff report as a PDF."""

from pathlib import Path

import fitz


OUTPUT = Path(__file__).with_name("Rapport_P7_GL3_suivi_et_attentes.pdf")
REGULAR = "C:/Windows/Fonts/arial.ttf"
BOLD = "C:/Windows/Fonts/arialbd.ttf"
WIDTH, HEIGHT = 595.28, 841.89
MARGIN = 46
CONTENT_WIDTH = WIDTH - 2 * MARGIN
NAVY = (0.12, 0.22, 0.36)
BLUE = (0.91, 0.94, 0.98)
PALE = (0.96, 0.97, 0.98)
TEAL = (0.12, 0.48, 0.56)
GOLD = (0.94, 0.62, 0.18)
DARK = (0.14, 0.17, 0.21)
MUTED = (0.36, 0.40, 0.45)
WHITE = (1, 1, 1)
GREEN = (0.88, 0.95, 0.90)
RED = (0.98, 0.91, 0.88)

doc = fitz.open()
doc.set_metadata(
    {
        "title": "Bilan P7 - Supervision GL3",
        "author": "P7 - Supervision / Chef de projet",
        "subject": "Travail réalisé, techniques expliquées et attentes envers P1 à P6",
    }
)
regular_font = fitz.Font(fontfile=REGULAR)
bold_font = fitz.Font(fontfile=BOLD)
page_number = 0
page = None
y = 0


def new_page(label):
    global page, page_number, y
    page = doc.new_page(width=WIDTH, height=HEIGHT)
    page_number += 1
    y = 52
    page.draw_line((MARGIN, 39), (WIDTH - MARGIN, 39), color=(0.83, 0.86, 0.90), width=0.7)
    page.insert_text((MARGIN, 30), "PROJET GL3 / DÉTECTION DE CHUTES", fontname="arialb", fontfile=BOLD, fontsize=8, color=MUTED)
    page.insert_text((WIDTH - MARGIN - 150, 30), label, fontname="arial", fontfile=REGULAR, fontsize=8, color=MUTED)
    page.draw_line((MARGIN, HEIGHT - 39), (WIDTH - MARGIN, HEIGHT - 39), color=(0.83, 0.86, 0.90), width=0.7)
    page.insert_text((MARGIN, HEIGHT - 23), "Document de travail P7 - novembre 2026", fontname="arial", fontfile=REGULAR, fontsize=8, color=MUTED)
    page.insert_text((WIDTH - MARGIN - 40, HEIGHT - 23), f"{page_number} / 6", fontname="arial", fontfile=REGULAR, fontsize=8, color=MUTED)


def wrap_lines(value, font, size, width):
    lines = []
    for paragraph in str(value).split("\n"):
        if not paragraph:
            lines.append("")
            continue
        words = paragraph.split()
        line = ""
        for word in words:
            candidate = (line + " " + word).strip()
            if line and font.text_length(candidate, fontsize=size) > width:
                lines.append(line)
                line = word
            else:
                line = candidate
        lines.append(line)
    return lines


def put(value, size=10, color=DARK, is_bold=False, x=None, width=None, leading=None):
    global y
    font = bold_font if is_bold else regular_font
    x = MARGIN if x is None else x
    width = CONTENT_WIDTH if width is None else width
    leading = leading or size * 1.42
    for line in wrap_lines(value, font, size, width):
        if y + leading > HEIGHT - 56:
            raise RuntimeError(f"Page overflow near: {line[:60]}")
        if line:
            page.insert_text(
                (x, y + size),
                line,
                fontname="arialb" if is_bold else "arial",
                fontfile=BOLD if is_bold else REGULAR,
                fontsize=size,
                color=color,
            )
        y += leading


def heading(value, level=1):
    global y
    y += 4
    size = 18 if level == 1 else 12
    put(value, size, NAVY, True, leading=size * 1.3)
    y += 4


def paragraph(value, size=9.5, after=6, color=DARK):
    global y
    put(value, size, color, leading=size * 1.42)
    y += after


def bullet(value, size=9.2):
    global y
    put("• " + value, size, DARK, leading=size * 1.4)
    y += 3


def table(headers, rows, widths, size=8.2):
    global y
    x0 = MARGIN
    line_height = size * 1.3

    def lines(value, width, header=False):
        return wrap_lines(value, bold_font if header else regular_font, size, width - 12)

    header_height = max(max(1, len(lines(v, w, True))) for v, w in zip(headers, widths)) * line_height + 12
    page.draw_rect(fitz.Rect(x0, y, x0 + sum(widths), y + header_height), color=NAVY, fill=NAVY, width=0.5)
    x = x0
    for value, width in zip(headers, widths):
        baseline = y + 6 + size
        for line in lines(value, width, True):
            page.insert_text((x + 6, baseline), line, fontname="arialb", fontfile=BOLD, fontsize=size, color=WHITE)
            baseline += line_height
        x += width
    y += header_height

    for index, row in enumerate(rows):
        row_height = max(max(1, len(lines(v, w))) for v, w in zip(row, widths)) * line_height + 12
        fill = PALE if index % 2 == 0 else WHITE
        page.draw_rect(fitz.Rect(x0, y, x0 + sum(widths), y + row_height), color=(0.80, 0.83, 0.87), fill=fill, width=0.45)
        x = x0
        for value, width in zip(row, widths):
            baseline = y + 6 + size
            for line in lines(value, width):
                page.insert_text((x + 6, baseline), line, fontname="arial", fontfile=REGULAR, fontsize=size, color=DARK)
                baseline += line_height
            x += width
        y += row_height
    y += 10


def card(box, title, body, fill):
    x1, y1, x2, y2 = box
    page.draw_rect(fitz.Rect(*box), color=NAVY, fill=fill, width=1)
    page.insert_textbox(fitz.Rect(x1 + 7, y1 + 8, x2 - 7, y1 + 25), title, fontname="arialb", fontfile=BOLD, fontsize=9, color=NAVY, align=1)
    page.insert_textbox(fitz.Rect(x1 + 7, y1 + 29, x2 - 7, y2 - 6), body, fontname="arial", fontfile=REGULAR, fontsize=8.2, color=DARK, align=1)


# 1. Résumé
new_page("RÉSUMÉ")
y = 80
page.insert_text((MARGIN, y + 26), "Bilan P7", fontname="arialb", fontfile=BOLD, fontsize=27, color=NAVY)
y += 43
page.insert_text((MARGIN, y + 18), "Ce qui est fait, comment ça marche, et ce qu’il faut attendre de l’équipe", fontname="arial", fontfile=REGULAR, fontsize=12, color=TEAL)
y += 43
page.draw_rect(fitz.Rect(MARGIN, y, MARGIN + CONTENT_WIDTH, y + 84), color=BLUE, fill=BLUE, width=0)
page.insert_textbox(
    fitz.Rect(MARGIN + 14, y + 12, MARGIN + CONTENT_WIDTH - 14, y + 74),
    "Le broker MQTT sécurisé est en marche. Les certificats, les règles d’accès, le contrat et la préparation de la supervision sont en place. La prochaine étape dépend des modules des autres agents et de la liste définitive des chambres.",
    fontname="arialb", fontfile=BOLD, fontsize=11, color=NAVY,
)
y += 101
heading("État du travail")
table(
    ["Partie", "État actuel"],
    [
        ("Contrat et documents", "Les 7 décisions sont dans CONTRAT_MQTT.md. Le dossier PDF a ses figures 4 et 8 corrigées; le guide mentionnait déjà les 4 VLAN dans la tâche P4."),
        ("Certificats", "CA, certificat broker et certificats clients générés; CN et signatures vérifiés. Durée: certificats agents/broker 1 an, CA 10 ans."),
        ("Broker", "Mosquitto tourne avec TLS/mTLS sur le port 8883. Publication de vision_ch12 vers chambre12 acceptée; publication vers chambre13 refusée."),
        ("ACL Vision", "Seule vision_ch12 est configurée pour l’instant. Le générateur ajoute les autres chambres une fois la liste connue."),
        ("Supervision", "Agent P7, configuration Prometheus et tableau Grafana préparés. Le stack supervision attend un mot de passe Grafana local avant démarrage."),
    ],
    [112, CONTENT_WIDTH - 112],
    size=8.1,
)
paragraph("Important : les clés privées sont ignorées par Git. Ne jamais déposer ca.key ni une clé d’agent dans un dépôt partagé.", 9.2, 4)

# 2. Concepts simples
new_page("VUE SIMPLE")
heading("Comment les morceaux travaillent ensemble")
paragraph("Chaque agent produit ou lit de petits messages JSON. Le broker MQTT les distribue aux seuls abonnés autorisés. La vidéo reste sur la passerelle : seuls des événements pseudonymisés circulent.", 10)
cy, box_width, box_height = 132, 145, 78
card((MARGIN, cy, MARGIN + box_width, cy + box_height), "Agents du projet", "Vision, vérification, sécurité, communication", BLUE)
card((MARGIN + 178, cy, MARGIN + 178 + box_width, cy + box_height), "Broker Mosquitto", "Connexion chiffrée TLS/mTLS\nPort 8883", GREEN)
card((MARGIN + 356, cy, MARGIN + 356 + box_width, cy + box_height), "Services abonnés", "Autres agents et supervision", PALE)
for start, end in [((MARGIN + box_width + 2, cy + box_height / 2), (MARGIN + 178 - 5, cy + box_height / 2)), ((MARGIN + 178 + box_width + 2, cy + box_height / 2), (MARGIN + 356 - 5, cy + box_height / 2))]:
    page.draw_line(start, end, color=TEAL, width=1.8)
    page.draw_line((end[0] - 6, end[1] - 4), end, color=TEAL, width=1.8)
    page.draw_line((end[0] - 6, end[1] + 4), end, color=TEAL, width=1.8)
page.draw_rect(fitz.Rect(MARGIN + 120, cy + 94, MARGIN + 393, cy + 137), color=(0.80, 0.83, 0.87), fill=PALE, width=0.7)
page.insert_textbox(fitz.Rect(MARGIN + 128, cy + 101, MARGIN + 385, cy + 130), "ACL = règles qui disent quel agent peut publier ou lire chaque topic.", fontname="arial", fontfile=REGULAR, fontsize=9, color=NAVY, align=1)
y = cy + 155
heading("Les mots techniques, simplement", 2)
for item in [
    "TLS chiffre la connexion entre un agent et le broker. Une personne qui observe le réseau ne peut pas lire les messages en clair.",
    "mTLS ajoute une vérification dans les deux sens : le broker vérifie le certificat de l’agent, et l’agent vérifie celui du broker.",
    "CA (autorité de certification) : la racine de confiance qui signe les certificats. Sa clé privée ca.key peut créer de nouvelles identités; elle reste secrète.",
    "CN : le nom inscrit dans un certificat, par exemple vision_ch12. Mosquitto utilise ce nom comme identité MQTT.",
    "SAN : les noms et adresses autorisés pour le certificat serveur. Celui du broker contient mosquitto, localhost et 127.0.0.1.",
    "QoS 1 : MQTT confirme la livraison au broker. Cela ne remplace pas une file durable côté agent si le broker tombe.",
    "Last Will : message préparé à l’avance; si le broker perd un agent sans fermeture propre, il publie son statut hors_ligne.",
]:
    bullet(item, 9)

# 3. Décisions et livrables
new_page("TRAVAIL P7")
heading("Ce qui a été fait")
table(
    ["Décision du journal", "Application"],
    [
        ("1. IP d’isolement", "L’exemple utilise 10.10.20.10, l’adresse de la passerelle edge dans le VLAN 20."),
        ("2. Quatre zones", "La figure 4 montre Passerelle, Serveurs, Administration et Quarantaine. La caméra analogique est sans IP ni VLAN."),
        ("3. Nom d’équipement", "Les alertes sécurité identifient l’agent Vision comme vision_chNN, en accord avec son CN."),
        ("4. ACL Vision", "Vision publie uniquement pour sa chambre. generate_acl.py produit les règles à partir de la liste des chambres."),
        ("5. Annulation", "Le contrat dit que comm arrête les relances; verif marque ref_id annulé et journalise sans republier."),
        ("6. Alerte de sécurité", "comm notifie l’équipe technique pour isolement seulement; le niveau alerte reste visible dans Grafana."),
        ("7. Bascule broker", "Le statut en_ligne est republié à chaque connexion. Le contrat demande à Vision une file SQLite pour les alertes non confirmées."),
    ],
    [130, CONTENT_WIDTH - 130],
    size=8.0,
)
heading("Fichiers P7 ajoutés ou mis à jour", 2)
for item in [
    "CONTRAT_MQTT.md : contrat v1.0 de travail et tableau de validation P1-P7.",
    "resource/Dossier_architecture_detection_chutes_GL3_v2.pdf : figures 4 et 8 remplacées par des schémas corrigés.",
    "broker/mosquitto/config et broker/docker-compose.yml : broker TLS/mTLS, accès anonyme interdit, port 1883 fermé, droits par agent.",
    "broker/generate_certs.py et broker/generate_acl.py : outils pour créer les certificats et les règles des chambres.",
    "supervision/agent.py, Dockerfile, Prometheus et Grafana : agent P7, mesures et tableau de bord préparés.",
]:
    bullet(item, 8.9)

# 4. Certificats et ACL
new_page("SÉCURITÉ")
heading("Certificats et droits : à quoi ils servent")
paragraph("Un certificat ressemble à un badge numérique. Il indique le nom d’un programme; la clé privée correspondante sert à prouver qu’il possède ce badge.", 9.5)
card((MARGIN, 126, MARGIN + 143, 197), "CA GL3", "ca.crt = partie publique\nca.key = secret de signature", GOLD)
card((MARGIN + 180, 126, MARGIN + 326, 197), "Broker", "broker.crt / broker.key\nSAN : mosquitto", GREEN)
card((MARGIN + 363, 126, MARGIN + CONTENT_WIDTH, 197), "Agents", "un certificat et une clé\npar agent", BLUE)
for start, end in [((MARGIN + 145, 160), (MARGIN + 176, 160)), ((MARGIN + 145, 164), (MARGIN + 359, 164))]:
    page.draw_line(start, end, color=TEAL, width=1.4)
    page.draw_line((end[0] - 6, end[1] - 4), end, color=TEAL, width=1.4)
    page.draw_line((end[0] - 6, end[1] + 4), end, color=TEAL, width=1.4)
y = 216
heading("Certificats générés", 2)
for item in [
    "CA locale : certs/ca.crt et certs/ca.key. La CA expire dans 10 ans.",
    "Broker : certs/broker.crt et broker.key; CN mosquitto et SAN mosquitto, localhost, 127.0.0.1. Expiration dans 1 an.",
    "Clients : vision_ch12, verif, securite, isolement, comm, supervision. Le CN correspond au nom de l’agent; expiration dans 1 an.",
    "Le broker monte seulement ca.crt et sa propre paire. Il ne reçoit ni ca.key ni les clés des agents.",
    "Les certificats clients sont sur ce PC, mais ne sont pas encore remis aux autres. Chacun doit recevoir sa paire par un canal sûr; ne jamais envoyer ca.key.",
    "Si HAProxy utilise un autre nom ou une autre IP que mosquitto, il faudra ajouter ce nom au SAN et refaire le certificat serveur.",
]:
    bullet(item, 9)
heading("ACL et limite à connaître", 2)
paragraph("Mosquitto refuse les connexions anonymes et identifie chaque agent par son CN. Pour Vision, vision_ch12 et le topic site/chambre12/chute ont des préfixes différents. Le motif natif %c ne peut pas transformer l’un en l’autre. Le générateur écrit donc une règle sûre pour chaque chambre connue.", 9.2)
paragraph("L’ACL chargée contient chambre12 seulement. Avec le certificat vision_ch12, la publication sur chambre12 a réussi; celle sur chambre13 a été refusée avec « Not authorized ».", 9.2)
heading("Port réseau", 2)
paragraph("8883/TCP est le port MQTT chiffré TLS/mTLS. 1883/TCP est désactivé. Les agents Docker doivent rejoindre gl3_net et utiliser l’hôte mosquitto.", 9.2)

# 5. Attentes envers P1-P6
new_page("ATTENTES ÉQUIPE")
heading("Ce qu’il faut recevoir des autres agents")
paragraph("Ces confirmations permettront de vérifier que le contrat correspond aux vrais modules. P7 pourra figer la v1.0 après les validations.", 9.5)
table(
    ["Personne", "À confirmer ou fournir", "Pourquoi P7 en a besoin"],
    [
        ("P1 - Vision", "Liste des chambres; confirmation du message de chute; preuve que les alertes non confirmées restent en SQLite jusqu’à l’envoi. Monter son certificat.", "Générer toutes les ACL et valider la reprise après bascule."),
        ("P2 - Vérification", "Valider chute, décision et annulation; marquer ref_id annulé, journaliser, ne rien republier. Monter son certificat.", "Confirmer les formats et intégrer la chaîne de décision."),
        ("P3 - Sécurité", "Valider equipement=vision_chNN, niveau, ip=10.10.20.10 et l’ordre d’isolement. Monter son certificat.", "Confirmer les messages et l’équipement visé."),
        ("P4 - Réseau", "Confirmer les 4 VLAN, l’IP 10.10.20.10, l’ouverture de 8883 et le comportement d’isolement.", "Aligner schéma, pare-feu et politique réseau."),
        ("P5 - Haute disponibilité", "Fournir le nom/IP final de HAProxy et le scénario de bascule; confirmer que les brokers ne partagent pas leur état.", "Le nom doit être dans le SAN; mesurer la reconnexion et les pertes possibles."),
        ("P6 - Communication", "Valider arrêt des relances à l’annulation et notification technique seulement pour isolement. Monter son certificat.", "Confirmer les effets de l’annulation et ajouter ensuite t_notification."),
    ],
    [86, 226, CONTENT_WIDTH - 312],
    size=7.4,
)
heading("Validation du contrat", 2)
paragraph("Chaque personne relit les sections qui lui sont attribuées à la section 9 de CONTRAT_MQTT.md puis répond « validé » ou demande une correction. Le tableau de cette section sert au suivi.", 9.2)
heading("Liste des chambres", 2)
paragraph("Le dépôt montre vision_ch12 comme seul exemple et seule chambre configurée. P7 attend la liste réelle de P1. Les noms des vidéos d’entraînement ne permettent pas de déduire les chambres de déploiement.", 9.2)

# 6. Prochaines étapes et limites
new_page("PROCHAINES ÉTAPES")
heading("Étapes suivantes, dans l’ordre")
for item in [
    "1. Obtenir de P1 les numéros de chambre réellement utilisés.",
    "2. Depuis la racine, générer les ACL : python broker/generate_acl.py --vision-rooms 12,13. Remplacer la liste par les vrais numéros, puis redémarrer le broker si elle change.",
    "3. Remettre à chaque personne ca.crt et sa propre paire certificat/clé par un canal sûr. Ne jamais partager ca.key ni commiter une clé privée.",
    "4. Demander à chaque agent de monter ses fichiers et régler TLS_CA, TLS_CERT et TLS_KEY. Le nom MQTT doit correspondre au CN.",
    "5. Pour démarrer la supervision, copier .env.example vers .env, choisir un mot de passe Grafana, puis lancer docker compose --env-file .env up --build -d depuis supervision/.",
    "6. Intégrer les modules, vérifier leurs droits ACL, compléter le tableau de validation et ajouter la mesure t_notification de P6.",
    "7. Après validation de P1 à P6, publier et figer CONTRAT_MQTT.md en v1.0.",
]:
    bullet(item, 8.9)
heading("Ce qui n’est pas terminé", 2)
for item in [
    "Prometheus/Grafana sont configurés mais pas démarrés; il manque le mot de passe Grafana local et les modules à intégrer.",
    "Les certificats clients sont générés sur ce PC, mais ne sont pas montés dans les conteneurs des autres agents.",
    "La file SQLite de Vision, le traitement de l’annulation par Vérification et les relances/notifications de Communication attendent les dépôts P1, P2 et P6.",
    "Le nom final de HAProxy n’est pas confirmé. S’il remplace mosquitto, le certificat serveur devra inclure ce nom dans son SAN.",
    "Le broker a modifié broker/mosquitto/data/mosquitto.db au démarrage. Vérifier ce fichier avant de préparer un commit.",
]:
    bullet(item, 8.7)
page.draw_rect(fitz.Rect(MARGIN, y + 3, MARGIN + CONTENT_WIDTH, y + 68), color=RED, fill=RED, width=0.5)
page.insert_textbox(
    fitz.Rect(MARGIN + 10, y + 10, MARGIN + CONTENT_WIDTH - 10, y + 61),
    "En bref : le broker sécurisé et la supervision sont préparés. Pour terminer, il faut la liste des chambres, les validations de P1 à P6 et leurs modules connectés avec leurs propres certificats.",
    fontname="arialb", fontfile=BOLD, fontsize=10, color=NAVY,
)

doc.save(OUTPUT, garbage=4, deflate=True)
doc.close()
print(OUTPUT.resolve(), OUTPUT.stat().st_size)
