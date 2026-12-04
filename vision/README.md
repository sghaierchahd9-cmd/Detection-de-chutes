# P1 — Agent Vision

P1 lit une caméra ou une vidéo, extrait les 33 points de pose avec MediaPipe, calcule des fenêtres temporelles de 30 images et applique le modèle LSTM. Il publie un événement de chute pseudonymisé sur le topic `site/{chambre}/chute`. La vidéo et les images ne sont pas envoyées à P2/P6 ; un aperçu local est partagé avec le tableau P6 pour la démonstration.

## Entrée et sortie

- Source : caméra disponible dans le conteneur (`/dev/video0` par défaut), fichier vidéo ou source vidéo compatible OpenCV selon le profil configuré.
- Modèle livré : `models/lstm_vision.pt`, configuration dans `models/lstm_vision.json` et standardiseur dans `models/standardizer.json`.
- Identité et topic : `AGENT_NAME=vision_ch12`, chambre 12, broker TLS/mTLS P5 sur `10.10.30.10:8883` dans l'intégration Containerlab.
- Si la connexion MQTT est indisponible, P1 place les événements dans une file SQLite persistante et les republie après reconnexion.

## Lancer le système intégré

La méthode recommandée est le lanceur général [`../README.md`](../README.md), qui démarre P1 à P7 et le réseau Containerlab ensemble. Pour démarrer seulement les agents sur un Containerlab déjà opérationnel, suivre [`reseau/containerlab/INTEGRATION_AGENTS_P5.md`](../reseau/containerlab/INTEGRATION_AGENTS_P5.md). P1 partage alors l'espace réseau du nœud `clab-gl3-edge`.

Sur Windows/WSL, vérifier d'abord que la caméra est transférée dans Ubuntu et visible par `ls /dev/video*`. Le lanceur utilise `/dev/video0` par défaut et refuse de signaler P1 comme démarré si la caméra configurée est absente. Pour une démonstration vidéo, régler dans `config/project.env` :

```dotenv
VISION_MODE=video
VISION_VIDEO_PATH="/mnt/c/Users/mon-compte/Videos/demo.mp4"
VISION_VIDEO_REPEAT_COUNT=6
```

La vidéo doit être accessible depuis Ubuntu/WSL. Pour revenir à la caméra, sélectionner `VISION_MODE=camera`.

## Voir la pose et les journaux

- Vue de l'image et des points du corps : <http://localhost:18080/vision>
- Tableau des alertes P6 : <http://localhost:18080>
- État et logs : `docker ps` puis `docker logs --tail 100 gl3-agent-vision` depuis Ubuntu/WSL.

Le point de vue dépend de la caméra et du cadrage. Une image noire, verte ou coupée indique un problème de source, d'exposition ou de dimensions ; cela ne prouve pas que la détection de chute a été validée.

## Évaluation et limites

L'évaluation quantitative du modèle est fondée sur Le2i avec séparation par scène (leave-one-scene-out). Une webcam peut être utilisée pour une démonstration fonctionnelle, mais ses performances ne sont pas quantifiées tant qu'aucune vidéo annotée de cette caméra n'a été évaluée. Le modèle est un prototype de laboratoire et ne remplace pas un dispositif médical.

Pour les détails sur les caractéristiques, l'entraînement, la cohérence du calcul en direct et le format d'événement P2, consulter [`README_passation.md`](README_passation.md), [`README_P2.md`](README_P2.md), [`CONTRAT.md`](CONTRAT.md) et le contrat MQTT à la racine.
