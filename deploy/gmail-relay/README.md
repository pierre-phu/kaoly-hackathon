# Relais Gmail (Apps Script)

Railway bloque le SMTP sortant sur l'offre Hobby : les confirmations et les factures partent donc par ce script,
déployé sur le compte de la boîte (alvea.agent@gmail.com), qui envoie le mail par l'API Gmail. Le serveur
(`hackkit.desk.mailbox.send`) l'utilise dès que `DESK_SEND_URL` est défini ; sinon il envoie en SMTP (en local).

## Installation (5 min, connecté à alvea.agent@gmail.com)

1. https://script.google.com → **Nouveau projet**, nommé `van-relay`.
2. Coller `Code.gs` à la place du contenu de `Code.gs`.
3. **Services** (« + » à gauche) → **Gmail API** → Ajouter (identifiant `Gmail`).
4. Choisir la fonction `setup` → **Exécuter** → autoriser. Le journal d'exécution affiche le jeton.
5. **Déployer → Nouveau déploiement** → type **Application Web** : exécuter en tant que **Moi**, accès
   **Tout le monde** → Déployer → autoriser (accès Gmail). Copier l'URL `https://script.google.com/macros/s/…/exec`.
6. Sur Railway (service `demo`) : `DESK_SEND_URL` = l'URL, `DESK_SEND_TOKEN` = le jeton. Les deux restent hors du dépôt.

Vérifier : `curl -sL <URL>` renvoie `{"ok":true,"relay":"van-app","configured":true}` (n'envoie rien).

Le jeton protège l'envoi : sans lui, le script refuse (`jeton refusé`). Pour le changer : relancer `setup`, puis
mettre à jour `DESK_SEND_TOKEN`. Une modification de `Code.gs` demande **Gérer les déploiements → Modifier →
Nouvelle version** (l'URL reste la même).
