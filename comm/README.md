# P6 — Communication soignant

P6 reçoit les décisions de P2 sur `site/+/decision`. Les alertes `alerte_confirmee` sont conservées dans SQLite et présentées en direct dans un tableau de bord web local. Les décisions `alerte_rejetee` ne déclenchent aucune notification.

Le tableau de bord permet d’acquitter une alerte ou de la signaler comme fausse. Dans ce dernier cas, P6 publie le message contractuel sur `site/{chambre}/annulation` pour que P2 arrête les relances. Lors du premier affichage, P6 enregistre `t_notification` et publie `site/{chambre}/notification`; P7 mesure le délai décision → affichage dans Grafana.

## Démarrage

Prérequis : le réseau Docker `gl3_net`, le broker TLS/mTLS et les certificats `ca.crt`, `comm.crt`, `comm.key` doivent exister. Le broker doit accepter le certificat client `comm` via son ACL. Le service utilise les paramètres MQTT de `config/common.env` et se connecte uniquement au port 8883.

Depuis `comm/` :

```bash
docker compose up --build -d
```

Ouvrir <http://localhost:8080>. L’interface est publiée uniquement sur la boucle locale de la machine hôte. Les données et horodatages sont conservés dans le volume Docker `comm-data`.

Pour utiliser le broker et le réseau P5 Containerlab actifs, suivre le profil intégré décrit dans [`reseau/containerlab/INTEGRATION_AGENTS_P5.md`](../reseau/containerlab/INTEGRATION_AGENTS_P5.md). Dans ce profil, l’interface est à `http://10.10.30.40:8080` depuis le VLAN Admin.

## Limites de cette première version

- Le tableau est une interface locale de démonstration; il faut le garder ouvert pour voir les alertes en direct. Il ne remplace pas une notification mobile ou un dispositif d’appel infirmier.
- `t_notification` correspond au moment où le navigateur affiche l’alerte et le confirme à P6. Le délai dépend donc de la connexion et de l’onglet du tableau de bord.
- L’interface n’a pas encore d’authentification utilisateur. Elle est limitée à `127.0.0.1`; ne pas la publier sur un réseau partagé avant d’ajouter une authentification.
- Le tableau de bord local et le broker doivent rester disponibles pour que l’acquittement ou l’annulation soient transmis.
