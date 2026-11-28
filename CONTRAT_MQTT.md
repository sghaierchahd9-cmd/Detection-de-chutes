# Contrat MQTT v1.0 — Détection de chutes GL3

**Auteur :** P7 (Supervision / Chef de projet)  
**Statut :** version de travail, à valider par P1 à P6 avant publication définitive  
**Référence :** dossier d’architecture GL3 v2 et journal des modifications de novembre 2026

Ce document fixe les topics, les formats de messages et les droits MQTT utilisés par les agents. Après validation et gel de la v1.0, tout changement passe par P7 et doit être annoncé à l’équipe.

## 1. Règles communes

- Aucune image ni aucun nom réel ne circule sur MQTT. Les messages contiennent uniquement des événements pseudonymisés (par exemple `chambre12`).
- Les messages sont en JSON encodé en UTF-8.
- Tout message contient `version`, `id`, `source` et `horodatage`.
- `version` vaut `1`. `id` est un identifiant unique du message. `horodatage` est au format ISO 8601 UTC, par exemple `2026-10-19T14:03:22Z`.
- `source` est le nom de l’agent qui publie. Il correspond exactement au CN du certificat client utilisé en mTLS.
- QoS 1 est utilisé pour les alertes et les événements; QoS 0 pour les heartbeats.
- `id` identifie le message publié. `ref_id` identifie le message métier auquel il répond; il conserve le même identifiant d’un bout à l’autre de la chaîne.
- Les topics `site/{chambre}/...` contiennent toujours `chambre` dans le JSON. Les topics `agents/...` contiennent `source` et les champs communs, sans champ `chambre` obligatoire.
- Un champ optionnel absent ne doit pas provoquer d’erreur. Un agent ignore les champs inconnus.

## 2. Noms des agents

Les noms sont en minuscules, sans espaces ni accents. Le tiret bas est permis; `/`, `+` et `#` sont interdits. Le nom sert de valeur `source`, de segment dans `agents/{agent}/...` et de CN du certificat.

| Agent | Responsable | Nom |
|---|---|---|
| Vision | P1 | `vision_chNN` (un agent par chambre; `NN` est le numéro de chambre) |
| Vérification | P2 | `verif` |
| Sécurité IA | P3 | `securite` |
| Exécuteur d’isolement | P4 | `isolement` |
| Communication | P6 | `comm` |
| Supervision | P7 | `supervision` |

## 3. Topics

`{chambre}` suit le format `chambreNN`; `{agent}` est un nom défini à la section 2.

| Topic | Publie | Lit | QoS | Retained |
|---|---|---|---:|---|
| `site/{chambre}/chute` | `vision_chNN` de la chambre | `verif`, `securite`, `supervision` | 1 | non |
| `site/{chambre}/decision` | `verif` | `comm`, `supervision` | 1 | non |
| `site/{chambre}/annulation` | `comm` | `verif`, `supervision` | 1 | non |
| `site/{chambre}/notification` | `comm` | `supervision` | 1 | non |
| `agents/{agent}/heartbeat` | chaque agent | `supervision`, `securite` | 0 | non |
| `agents/{agent}/status` | chaque agent; Last Will en cas de perte | `supervision`, `securite` | 1 | oui |
| `agents/isolement/resultat` | `isolement` | `supervision` | 1 | non |
| `securite/alerte` | `securite` | `comm`, `supervision` | 1 | non |
| `securite/isolement` | `securite` | `isolement`, `supervision` | 1 | non |
| `supervision/alerte_technique` | `supervision` | `comm` | 1 | non |

Les droits wildcard sont détaillés à la §6 : `securite` lit `site/#` et `agents/#` pour analyser le trafic; `supervision` lit les topics `site/#`, `agents/#`, `securite/#` et `supervision/#` pour agréger les événements.

## 4. Formats des messages

Les valeurs ci-dessous sont des exemples. Les champs communs restent obligatoires même lorsqu’ils ne sont pas répétés dans une description.

### 4.1 Chute (P1 vers P2)

**Topic :** `site/{chambre}/chute`

```json
{
  "version": 1,
  "id": "a1b2c3",
  "source": "vision_ch12",
  "chambre": "chambre12",
  "horodatage": "2026-10-19T14:03:22Z",
  "confiance": 0.93,
  "duree_sol_s": 4.2,
  "vitesse_descente": 1.8,
  "mouvement_apres_chute": 0.05
}
```

Champs optionnels si une deuxième caméra existe : `camera` (numéro de caméra) et `confirmation_camera2` (booléen indiquant si elle a confirmé la chute). P1 ne les envoie que si cette caméra existe; P2 fonctionne sans eux.

### 4.2 Décision (P2 vers P6)

**Topic :** `site/{chambre}/decision`

```json
{
  "version": 1,
  "id": "d4e5f6",
  "ref_id": "a1b2c3",
  "source": "verif",
  "chambre": "chambre12",
  "horodatage": "2026-10-19T14:03:25Z",
  "decision": "alerte_confirmee",
  "score": 0.88,
  "t_detection": "2026-10-19T14:03:22Z"
}
```

`decision` vaut `alerte_confirmee` ou `alerte_rejetee`. `ref_id` est l’`id` du message de chute. `t_detection` est recopié du message de chute pour mesurer la latence. `score` est facultatif et, lorsqu’il est fourni, doit être une probabilité calibrée comprise entre 0 et 1; un filtre provisoire ne doit pas recopier la confiance Vision dans ce champ.

### 4.3 Annulation (P6 vers P2)

**Topic :** `site/{chambre}/annulation`

```json
{
  "version": 1,
  "id": "k1l2m3",
  "ref_id": "a1b2c3",
  "source": "comm",
  "chambre": "chambre12",
  "horodatage": "2026-10-19T14:04:10Z",
  "motif": "fausse_alerte_verifiee"
}
```

Lorsqu’un soignant déclare une fausse alerte vérifiée, `comm` arrête les relances et l’escalade. `ref_id` est l’`id` du message de chute d’origine (et donc le `ref_id` du message de décision associé). `verif` marque cette alerte comme annulée et la journalise, sans republier de décision. La supervision peut lire l’annulation; l’affichage Grafana des annulations reste une évolution optionnelle.

### 4.3.1 Notification affichée (P6 vers P7)

Après affichage d’une alerte confirmée dans le tableau de bord soignant, P6 enregistre `t_notification` dans sa base locale et publie sur `site/{chambre}/notification` les champs communs, `ref_id`, `t_detection`, `t_decision` et `t_notification`. P7 utilise `t_decision` et `t_notification` pour mesurer le délai P6; `t_detection` permet aussi de calculer la durée complète. Les décisions rejetées ne déclenchent pas de notification.

### 4.4 Heartbeat

**Topic :** `agents/{agent}/heartbeat`

```json
{
  "version": 1,
  "id": "h0001",
  "source": "vision_ch12",
  "horodatage": "2026-10-19T14:03:30Z",
  "etat": "ok"
}
```

Chaque agent publie un heartbeat toutes les 5 secondes. Après 3 heartbeats manqués (15 secondes), la supervision déclare l’agent en panne. `etat` vaut `ok` ou `degrade`.

### 4.5 Status et Last Will

**Topic :** `agents/{agent}/status` (QoS 1, retained)

À chaque connexion, y compris après une reconnexion ou une bascule vers l’autre broker, l’agent publie son statut `en_ligne` avec QoS 1 et `retain=true`. Il déclare aussi un Last Will `hors_ligne`, avec QoS 1 et `retain=true`, publié par le broker si celui-ci perd l’agent. Les deux messages portent les champs communs `version`, `id`, `source` et `horodatage`.

Les brokers ne partagent ni leurs sessions ni leurs messages. L’agent Vision conserve donc les alertes non confirmées dans une file SQLite et les renvoie après reconnexion. Il ne retire une alerte de la file qu’après confirmation d’envoi. Le test de panne vérifie la reconnexion et le renvoi de la file; il ne suppose pas une absence absolue de perte au moment précis d’une panne de broker.

### 4.6 Alerte de sécurité (P3)

**Topic :** `securite/alerte`

```json
{
  "version": 1,
  "id": "s1t2u3",
  "source": "securite",
  "horodatage": "2026-10-19T14:09:50Z",
  "equipement": "vision_ch12",
  "score": 0.71,
  "niveau": "alerte",
  "raison": "flood_messages"
}
```

`equipement` identifie l’agent Vision concerné (`vision_chNN`), conformément au CN du certificat; les caméras n’ont pas d’adresse IP propre. `niveau` vaut `alerte` (premier seuil) ou `isolement` (second seuil). Pour `isolement`, `comm` notifie l’équipe technique, pas les soignants. Le niveau `alerte` reste visible dans Grafana sans notification.
Dans les messages P3, `score` est un indice heuristique de sévérité compris entre 0 et 1, pas une probabilité calibrée.

### 4.7 Isolement (P3 vers P4)

**Topic :** `securite/isolement`

```json
{
  "version": 1,
  "id": "x7y8z9",
  "source": "securite",
  "horodatage": "2026-10-19T14:10:05Z",
  "action": "isoler",
  "equipement": "vision_ch12",
  "ip": "10.10.20.10",
  "score": 0.92,
  "raison": "flood_messages"
}
```

`action` vaut `isoler` ou `lever`. L’adresse `10.10.20.10` est celle de la passerelle edge (VLAN 20), seule partie du système Vision qui possède une adresse IP et peut parler MQTT. P4 bloque cette passerelle; l’isolement peut donc interrompre les agents Vision hébergés dessus. P4 exécute le blocage et P7 trace l’ordre dans Grafana. Si le broker est injoignable, P3 peut appeler directement l’API de P4.
Le champ `score` conserve le sens d’indice heuristique défini en §4.6.

### 4.8 Alerte technique (P7 vers P6)

**Topic :** `supervision/alerte_technique`

```json
{
  "version": 1,
  "id": "t4e5c6",
  "source": "supervision",
  "horodatage": "2026-10-19T14:05:00Z",
  "agent_en_panne": "vision_ch12",
  "gravite": "critique",
  "detail": "3 heartbeats manqués"
}
```

### 4.9 Résultat d’isolement (P4 vers P7)

**Topic :** `agents/isolement/resultat` (QoS 1, non retained)

Le message porte les champs communs, `ref_id` (identifiant de l’ordre reçu), `action` (`isoler` ou `lever`), `equipement`, `resultat` (`ok`, `refuse` ou `erreur`) et `horodatage`. `detail` et `duree_execution_ms` sont facultatifs.

## 5. Mesure de latence

L’objectif est d’environ 7 secondes. Chaque étape conserve `t_detection` (horodatage de P1) et ajoute son propre horodatage.

| Étape | Responsable | Budget |
|---|---|---:|
| Détection | P1 | environ 2 s |
| Transport sécurisé | P5 | moins de 0,5 s |
| Vérification | P2 | environ 3 s |
| Notification | P6 | moins de 1 s |

P6 enregistre `t_notification` dans sa base. P7 calcule les durées et les affiche dans Grafana; P5 les mesure avec Wireshark et Prometheus.

## 6. Droits d’accès (ACL)

Le principe du moindre privilège s’applique à tous les agents. L’identité MQTT est le CN du certificat client. Les connexions anonymes sont interdites; TLS et mTLS sont obligatoires. Toute publication ou lecture hors des droits ci-dessous doit être refusée par le broker.

| Agent | Peut publier | Peut lire |
|---|---|---|
| `vision_chNN` | `site/chambreNN/chute`, `agents/vision_chNN/#` | rien |
| `verif` | `site/+/decision`, `agents/verif/#` | `site/+/chute`, `site/+/annulation` |
| `comm` | `site/+/annulation`, `site/+/notification`, `agents/comm/#` | `site/+/decision`, `securite/alerte`, `supervision/alerte_technique` |
| `securite` | `securite/alerte`, `securite/isolement`, `agents/securite/#` | `site/#`, `agents/#` |
| `isolement` | `agents/isolement/#` | `securite/isolement` |
| `supervision` | `supervision/alerte_technique`, `agents/supervision/#` | `site/#`, `agents/#`, `securite/#`, `supervision/#` |

Pour chaque chambre `NN`, `vision_chNN` publie uniquement sur `site/chambreNN/chute` et `agents/vision_chNN/#`, et ne lit aucun topic. Une publication sur la chambre d’un autre agent doit être refusée. Le générateur `broker/generate_acl.py` applique une règle unique de provisionnement à la liste des CN Vision et produit les entrées Mosquitto correspondantes. Cette génération est nécessaire car les topics contiennent `chambreNN` tandis que le CN est `vision_chNN`; une substitution native `%c` ne transforme pas le préfixe `vision_` en `chambre`.

## 7. Ports du broker (référence pour P4)

| Port | Usage |
|---|---|
| `8883/TCP` | MQTT sur TLS/mTLS; seul port ouvert aux agents |
| `1883/TCP` | bloqué : aucun listener ni accès réseau autorisé |

Le pare-feu n’autorise que les flux de la matrice de P4. HAProxy fonctionne en mode TCP sans déchiffrer TLS afin de préserver mTLS.

## 8. Calendrier de validation

1. P7 transmet la version de travail à l’équipe.
2. P1 à P6 relisent leur partie et répondent « validé » ou demandent une correction.
3. Après validation, P7 publie et fige la v1.0 dans Git.
4. Tout changement ultérieur passe par P7 et est annoncé au point d’équipe.

## 9. Validation par l’équipe

| Personne | Partie à vérifier | Validé |
|---|---|---|
| P1 | §4.1 (chute) | ☐ |
| P2 | §4.1, §4.2, §4.3 | ☐ |
| P3 | §4.6, §4.7, §6 | ☐ |
| P4 | §4.7, §7 | ☐ |
| P5 | §5, §7 | ☐ |
| P6 | §4.2, §4.3, §4.8 | ☐ |
| P7 | document complet | ☐ |
