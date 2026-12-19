# Mails de test (#18) : 10/10 passent

Rejoué le 19/12/2026 13:06 sur `http://localhost:8765` (heure simulée 09:30). Jeu de mails : [`mails.yaml`](mails.yaml).

| Cas | Résultat | Client | Machine | Priorité | Contrat | Technicien |
|---|---|---|---|---|---|---|
| 1-fautes-demo | ✅ | CLI-11016 | EQ-116207 | P1 | — | Franck Blanchard 10:05 |
| 2-premium-four-p1 | ✅ | CLI-12014 | EQ-128403 | P1 | Premium | Bruno Dumas 10:10 |
| 3-confort-p2 | ✅ | CLI-11268 | EQ-119243 | P2 | Confort | Bruno Dupuis 12:05 |
| 4-homonyme | ✅ | CLI-14944 | EQ-162074 | P1 | — | Mélanie Dufour 10:05 |
| 5-telephone-seul | ✅ | CLI-10077 | EQ-100625 | P1 | Premium | Maxime Dupuis 10:25 |
| 6-siret-seul | ✅ | CLI-12014 | EQ-128379 | P3 | Premium | Bruno Dumas 10:10 |
| 7-lyon | ✅ | 411LY0242 | EQ-114485 | P2 | Premium | Hélène Dumas 10:05 |
| 8-client-invente | ✅ | nouveau | — | P1 | — | Chloé Arnaud 10:20 |
| 9-client-flou-machine-hors-contrat | ✅ | CLI-11857 | EQ-126530 | P1 | — | Benoît Ferreira 10:05 |
| 10-devis-p3 | ✅ | CLI-11271 | — | P3 | Confort | Maxime Dupuis 14:55 |


**Ce que ce jeu couvre :** du mail au technicien (lecture Claude, client, machine, contrat, heure limite, question
« êtes-vous déjà client ? », affectation, mail de confirmation). **Pas encore :** l'écran technicien, le compte rendu et la
facture (#11-#17, Thomas) ; à ajouter ici quand ils sont fusionnés.

**Limites constatées :**
- Les adresses des données sont synthétiques : quand la rue n'existe pas, le géocodage prend le centre de l'arrondissement.
  Plusieurs clients tombent alors au même point, d'où des détours « 10 min (0,0 km) » (le temps de se garer seulement).
- Client et machine sont retrouvés par les versions provisoires de `intake.py` tant que `Brain.find_client` /
  `Brain.find_machine` (#4, #5) ne sont pas fusionnés.

### 1-fautes-demo ✅

Le client de démo, avec fautes de frappe et abréviations, sans SIRET ni téléphone.

- Claude : Marcher Express · 75008 · machine à glaçons Glaceo · P1 (Plus de glace pour le service de midi, donc le service est directement en jeu.)
- Client : CLI-11016 (confiance 95%, name_postcode) · machine EQ-116207 · contrat aucun · avant 12-01 13:30
- Affectation : Franck Blanchard (E081) à 10:05 · Franck Blanchard est retenu car il arrive à 10:05 avec un détour de 10 min (0.0 km), inséré en position 1 de sa tournée d'une visite, avant l'échéance de 13:30 pour la demande P1 ; Chloé Arnaud, également à 10:05, a un détour de 13 min.

### 2-premium-four-p1 ✅

Client sous contrat Premium, P1 : heure limite 4 h ouvrées, technicien cuisine.

- Claude : La Table du Marché · 75002 · Four mixte Thermaline du comptoir · P1 (Four en panne avant le service de midi avec 60 couverts prévus, le service est directement en jeu.)
- Client : CLI-12014 (confiance 100%, name_postcode) · machine EQ-128403 · contrat Premium · avant 12-01 13:30
- Affectation : Bruno Dumas (E075) à 10:10 · Bruno Dumas est choisi car il arrive à 10:10 avec un détour de 12 min (0.6 km) et insère la demande en position 1 de sa tournée d'une visite, avant l'échéance de 13:30, devant Julien Moreau (détour de 13 min, même arrivée à 10:10) parmi 11 techniciens évalués.

### 3-confort-p2 ✅

Client sous contrat Confort, panne gênante mais pas bloquante : heure limite 24 h ouvrées.

- Claude : Le Tacos City · None · vitrine réfrigérée dans la cour · P2 (Panne gênante avec bruit, la vitrine refroidit encore donc une solution d'attente existe.)
- Client : CLI-11268 (confiance 90%, name) · machine EQ-119243 · contrat Confort · avant 12-03 13:30
- Affectation : Bruno Dupuis (E063) à 12:05 · Bruno Dupuis est retenu car il arrive à 12:05 avec un détour de 10 min (0.0 km), en position 2 de sa tournée de 2 visites, avant l'échéance du 03/12 à 13:30, devant Thomas Huet (détour de 16 min) parmi 29 techniciens évalués.

### 4-homonyme ✅

Deux clients portent exactement ce nom (75007 et 75009) : le code postal tranche.

- Claude : Snack Wok Express Gare · 75009 · Armoire réfrigérée Kalda du labo · P1 (Armoire froide à l'arrêt de refroidissement avec denrées en jeu, risque de perte de marchandise.)
- Client : CLI-14944 (confiance 95%, name_postcode) · machine EQ-162074 · contrat aucun · avant 12-01 13:30
- Affectation : Mélanie Dufour (E065) à 10:05 · Mélanie Dufour est choisie parmi 29 techniciens évalués : elle arrive à 10:05 avec un détour de 10 min (0.0 km), en position 1 de sa tournée d'1 visite, avant l'échéance du 01/12 à 13:30. Chloé Arnaud arrive aussi à 10:05 avec un détour de 10 min.

### 5-telephone-seul ✅

Nom mal orthographié, pas d'adresse, seulement le téléphone.

- Claude : Pausa Caffé · None · chambre froide négative · P1 (Chambre froide négative en défaut de température avec des denrées potentiellement en jeu.)
- Client : CLI-10077 (confiance 95%, phone) · machine EQ-100625 · contrat Premium · avant 12-01 13:30
- Affectation : Maxime Dupuis (E048) à 10:25 · Maxime Dupuis est choisi car il arrive à 10:25 avec un détour de 48 min (14.0 km), inséré en position 1 de sa tournée d'une visite, contre 95 min pour Maxime Carre arrivant aussi à 10:25, sur 29 techniciens évalués.

### 6-siret-seul ✅

Seulement le SIRET, aucune adresse ; lave-vaisselle, pas urgent.

- Claude : None · None · lave-vaisselle à capot · P3 (Le client indique que ce n'est pas urgent : il s'agit d'un problème de qualité de lavage sans denrées ni service à l'arrêt.)
- Client : CLI-12014 (confiance 99%, siret) · machine EQ-128379 · contrat Premium · avant 12-03 13:30
- Affectation : Bruno Dumas (E075) à 10:10 · Bruno Dumas est retenu pour la demande P3 car son arrivée à 10:10 est possible avant l'échéance du 03/12 à 13:30, avec un détour de 10 min (0.0 km) en position 1 de sa tournée de 2 visites, contre 13 min pour Julien Moreau arrivé également à 10:10.

### 7-lyon ✅

Client de l'agence de Lyon : routage parmi les techniciens de Lyon.

- Claude : Maison Pradel · 69003 · Machine à glaçons Frigonord du comptoir · P2 (Fuite d'eau sur une machine à glaçons, gênante mais sans denrées immédiatement menacées ni arrêt total du service.)
- Client : 411LY0242 (confiance 95%, name_postcode) · machine EQ-114485 · contrat Premium · avant 12-03 13:30
- Affectation : Hélène Dumas (E093) à 10:05 · Hélène Dumas est choisie car elle arrive à 10:05 avec un détour de 10 min (0.1 km) en position 1 de sa tournée d'une visite, devant Romain Maillard arrivé à 15:05 avec un détour de 11 min, sur 10 techniciens évalués.

### 8-client-invente ✅

Client qui n'existe pas : une seule question, puis « non » → nouveau client à la grille.

- Claude : Le Comptoir des Lilas · 93260 · Chambre froide · P1 (Chambre froide qui ne refroidit plus, avec des denrées potentiellement en jeu.)
- Client : nouveau client (confiance 78%, name) · machine — · contrat aucun · avant 12-01 13:30
- Affectation : Chloé Arnaud (E050) à 10:20 · Chloé Arnaud est choisie car elle arrive à 10:20 avec un détour de 42 min (11.6 km), inséré en position 1 de sa tournée d'une visite, soit moins que Maxime Carre (88 min) à même heure d'arrivée, sur 29 techniciens évalués.

### 9-client-flou-machine-hors-contrat ✅

Client existant mal nommé et sans adresse → question ; la réponse l'identifie. La machine n'est PAS couverte par son contrat Confort : on ne doit pas lui promettre la couverture (le litige « je suis sous contrat »).

- Claude : L'Atelier des Artistes · 75008 · armoire réfrigérée de la salle · P1 (Armoire de froid à l'arrêt, avec des denrées probablement en jeu, ce qui peut entraîner une perte de produits.)
- Client : CLI-11857 (confiance 100%, name_postcode) · machine EQ-126530 · contrat aucun · avant 12-03 13:30
- Affectation : Benoît Ferreira (E077) à 10:05 · Benoît Ferreira est retenu car son détour de 50 min (14.6 km) est inférieur à celui de Maxime Carre (58 min), avec une arrivée à 10:05 pour la demande P1 avant le 03/12 à 13:30, parmi 29 techniciens évalués.

### 10-devis-p3 ✅

Demande de devis, aucune machine en panne : P3, pas d'urgence.

- Claude : Au Fournil d'Antan · 75012 · Vitrine réfrigérée · P3 (Demande de devis sans panne, le client indique que ce n'est pas urgent.)
- Client : CLI-11271 (confiance 100%, name_postcode) · machine — · contrat Confort · avant 12-03 13:30
- Affectation : Maxime Dupuis (E048) à 14:55 · Maxime Dupuis est retenu pour la demande P3 car son arrivée à 14:55 respecte l'échéance du 03/12 à 13:30 avec un détour de 10 min (0.0 km) en position 3 de sa tournée de 2 visites, parmi 29 techniciens évalués.
