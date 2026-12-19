# Mails de test (#18) : 14/14 passent

Rejoué le 19/12/2026 17:16 sur `http://localhost:8765` (heure simulée 10:40). Jeu de mails : [`mails.yaml`](mails.yaml).

| Cas | Résultat | Client | Machine | Priorité | Contrat | Technicien |
|---|---|---|---|---|---|---|
| 0-qr-bagel-corner | ✅ | CLI-11885 | EQ-126848 | P1 | Essentiel | Yasmine Julien 11:05 |
| 0b-jure-bagel-corner-libre | ✅ | CLI-11885 | EQ-126848 | P1 | Essentiel | Yasmine Julien 11:05 |
| 0c-jure-bagel-corner-minimal | ✅ | CLI-11885 | EQ-126848 | P1 | Essentiel | Sarah Carre 11:10 |
| 0d-jure-bagel-corner-vitrine | ✅ | CLI-11885 | EQ-126856 | P1 | Essentiel | Sarah Carre 11:10 |
| 1-fautes-demo | ✅ | CLI-11016 | EQ-116207 | P1 | — | Maxime Dupuis 11:15 |
| 2-premium-four-p1 | ✅ | CLI-12014 | EQ-128403 | P1 | Premium | Bruno Dumas 11:20 |
| 3-confort-p2 | ✅ | CLI-11268 | EQ-119243 | P2 | Confort | Bruno Dupuis 12:05 |
| 4-homonyme | ✅ | CLI-14944 | EQ-162074 | P1 | — | Maxime Carre 11:15 |
| 5-telephone-seul | ✅ | CLI-10077 | EQ-100625 | P1 | Premium | Thomas Huet 11:30 |
| 6-siret-seul | ✅ | CLI-12014 | EQ-128379 | P3 | Premium | Bruno Dumas 11:20 |
| 7-lyon | ✅ | 411LY0242 | EQ-114485 | P2 | Premium | Hélène Dumas 11:15 |
| 8-client-invente | ✅ | nouveau | — | P1 | — | Thomas Huet 11:20 |
| 9-client-flou-machine-hors-contrat | ✅ | CLI-11857 | EQ-126530 | P1 | — | Maxime Dupuis 11:15 |
| 10-devis-p3 | ✅ | CLI-11271 | — | P3 | Confort | Maxime Dupuis 16:05 |


**Ce que ce jeu couvre :** du mail au technicien (lecture Claude, client, machine, contrat, heure limite, question
« êtes-vous déjà client ? », affectation, mail de confirmation). **Pas encore :** l'écran technicien, le compte rendu et la
facture (#11-#17, Thomas) ; à ajouter ici quand ils sont fusionnés.

**Limites constatées :**
- Les adresses des données sont synthétiques : quand la rue n'existe pas, le géocodage prend le centre de l'arrondissement.
  Plusieurs clients tombent alors au même point, d'où des détours « 10 min (0,0 km) » (le temps de se garer seulement).
- Client et machine sont retrouvés par les versions provisoires de `intake.py` tant que `Brain.find_client` /
  `Brain.find_machine` (#4, #5) ne sont pas fusionnés.

### 0-qr-bagel-corner ✅

Le mail du QR code, mot pour mot : Bagel Corner, chambre froide négative au vrai historique, contrat Essentiel qui arrive à échéance.

- Claude : Bagel Corner Gare 44 · None · Chambre froide négative Frigonord dans la réserve · P1 (Chambre froide négative à l'arrêt avec toute la marchandise du rush de midi à l'intérieur.)
- Client : CLI-11885 (confiance 95%, name_address) · machine EQ-126848 · contrat Essentiel · avant 12-08 08:40
- Affectation : Yasmine Julien (E051) à 11:05 · Yasmine Julien est retenue parmi 29 techniciens évalués car elle arrive à 11:05 avec un détour de 10 min (0.1 km), soit 7 min de moins que Sarah Carre (17 min, arrivée 11:10).

### 0b-jure-bagel-corner-libre ✅

Un juré réécrit le mail de démo à sa façon : fautes, abréviations, sans marque ni « Gare 44 ».

- Claude : Bagel Corner · 75009 · Chambre froide négative de la réserve · P1 (Chambre froide à l'arrêt avec denrées en jeu, risque de perte de marchandise.)
- Client : CLI-11885 (confiance 95%, name_address) · machine EQ-126848 · contrat Essentiel · avant 12-08 08:40
- Affectation : Yasmine Julien (E051) à 11:05 · Yasmine Julien a été retenue parmi 29 techniciens car elle arrive à 11:05 avec un détour de 10 min (0.0 km), contre 17 min pour Sarah Carre, arrivée à 11:10, pour une demande P1 à traiter avant le 08/12 à 08:40.

### 0c-jure-bagel-corner-minimal ✅

Variante minimale : nom de l'établissement et code postal seulement, aucune adresse.

- Claude : Bagel Corner Gare · 75009 · chambre froide négative · P1 (Chambre froide à l'arrêt avec des surgelés en train de remonter en température.)
- Client : CLI-11885 (confiance 78%, name_postcode) · machine EQ-126848 · contrat Essentiel · avant 12-08 08:40
- Affectation : Sarah Carre (E091) à 11:10 · Sarah Carre est retenue car elle arrive à 11:10 avec un détour de 17 min (2.5 km) en position 2 de sa tournée d'une visite, contre 11:15 et 11 min pour Maxime Dupuis, parmi 29 techniciens évalués pour la demande P1.

### 0d-jure-bagel-corner-vitrine ✅

Même client, l'autre machine sous contrat : la vitrine du comptoir doit être distinguée de la chambre froide.

- Claude : Bagel Corner Gare 44 · 75009 · Vitrine réfrigérée Frigonord au comptoir · P1 (Vitrine de froid à l'arrêt avec des produits à 12 °C en plein service de midi, denrées en jeu.)
- Client : CLI-11885 (confiance 95%, name_address) · machine EQ-126856 · contrat Essentiel · avant 12-08 08:40
- Affectation : Sarah Carre (E091) à 11:10 · Sarah Carre est choisie car elle arrive à 11:10, avec un détour de 10 min (0.0 km) en position 2 de sa tournée de 2 visites, soit 5 min plus tôt que Maxime Dupuis (11:15, détour 11 min), parmi 29 techniciens évalués.

### 1-fautes-demo ✅

Le client de démo, avec fautes de frappe et abréviations, sans SIRET ni téléphone.

- Claude : Marcher Express · 75008 · machine à glaçons Glaceo · P1 (Plus de glace pour le service de midi, donc le service est directement en jeu.)
- Client : CLI-11016 (confiance 95%, name_address) · machine EQ-116207 · contrat aucun · avant 12-01 14:40
- Affectation : Maxime Dupuis (E048) à 11:15 · Maxime Dupuis est retenu car il arrive à 11:15 avec un détour de 15 min (1,8 km) et une insertion en position 1 de sa tournée d'une visite, avant l'échéance du 01/12 à 14:40, alors que Maxime Carre, arrivant aussi à 11:15, impose un détour de 58 min parmi les 29 techniciens évalués.

### 2-premium-four-p1 ✅

Client sous contrat Premium, P1 : heure limite 4 h ouvrées, technicien cuisine.

- Claude : La Table du Marché · 75002 · Four mixte Thermaline du comptoir · P1 (Four en panne avant le service de midi avec 60 couverts prévus, le service est directement en jeu.)
- Client : CLI-12014 (confiance 95%, name_address) · machine EQ-128403 · contrat Premium · avant 12-01 14:40
- Affectation : Bruno Dumas (E075) à 11:20 · Bruno Dumas est retenu pour cette demande P1 car il arrive à 11:20 avec un détour de 12 min (0.6 km), inséré en position 1 de sa tournée d'une visite, contre 19 min pour Émilie Breton, à égalité d'arrivée à 11:20, parmi 11 techniciens évalués.

### 3-confort-p2 ✅

Client sous contrat Confort, panne gênante mais pas bloquante : heure limite 24 h ouvrées.

- Claude : Le Tacos City · None · vitrine réfrigérée dans la cour · P2 (Panne gênante avec bruit, la vitrine refroidit encore donc une solution d'attente existe.)
- Client : CLI-11268 (confiance 95%, name_address) · machine EQ-119243 · contrat Confort · avant 12-03 14:40
- Affectation : Bruno Dupuis (E063) à 12:05 · Bruno Dupuis est choisi pour la demande P2 car son détour est de 10 min (0.0 km), le plus faible, avec une arrivée à 12:05 avant l'échéance du 03/12 à 14:40, sur 29 techniciens évalués.

### 4-homonyme ✅

Deux clients portent exactement ce nom (75007 et 75009) : le code postal tranche.

- Claude : Snack Wok Express Gare · 75009 · Armoire réfrigérée Kalda du labo · P1 (Armoire froide à l'arrêt de refroidissement avec denrées en jeu, risque de perte de marchandise.)
- Client : CLI-14944 (confiance 79%, name_postcode) · machine EQ-162074 · contrat aucun · avant 12-01 14:40
- Affectation : Maxime Carre (E052) à 11:15 · Maxime Carre est choisi car il arrive à 11:15 avec un détour de 60 min (18.4 km) et une insertion en position 1 de sa tournée vide, avant l'échéance du 01/12 à 14:40 pour cette demande P1 ; Claire Brunet arrive aussi à 11:15 avec un détour de 60 min, parmi 29 techniciens évalués.

### 5-telephone-seul ✅

Nom mal orthographié, pas d'adresse, seulement le téléphone.

- Claude : Pausa Caffé · None · chambre froide négative · P1 (Chambre froide négative en défaut de température avec des denrées potentiellement en jeu.)
- Client : CLI-10077 (confiance 97%, phone) · machine EQ-100625 · contrat Premium · avant 12-01 14:40
- Affectation : Thomas Huet (E061) à 11:30 · Thomas Huet est retenu car il arrive à 11:30, avec un détour de 38 min (10.4 km) seulement, inséré en position 2 de sa tournée de 1 visite, avant l'échéance de 14:40 pour la P1 ; le suivant, Claire Brunet, arrive à 11:35 mais impose un détour de 95 min.

### 6-siret-seul ✅

Seulement le SIRET, aucune adresse ; lave-vaisselle, pas urgent.

- Claude : None · None · lave-vaisselle à capot · P3 (Le client indique que ce n'est pas urgent : il s'agit d'un problème de qualité de lavage sans denrées ni service à l'arrêt.)
- Client : CLI-12014 (confiance 99%, siret) · machine EQ-128379 · contrat Premium · avant 12-03 14:40
- Affectation : Bruno Dumas (E075) à 11:20 · Bruno Dumas est retenu pour la demande P3 car son arrivée à 11:20 est la plus rapide, avec un détour de 10 min (0,0 km) en position 1 de sa tournée de 2 visites, contre 13 min pour Julien Moreau (arrivée 11:45) parmi 11 techniciens évalués.

### 7-lyon ✅

Client de l'agence de Lyon : routage parmi les techniciens de Lyon.

- Claude : Maison Pradel · 69003 · Machine à glaçons Frigonord du comptoir · P2 (Fuite d'eau sur une machine à glaçons, gênante mais sans denrées immédiatement menacées ni arrêt total du service.)
- Client : 411LY0242 (confiance 95%, name_address) · machine EQ-114485 · contrat Premium · avant 12-03 14:40
- Affectation : Hélène Dumas (E093) à 11:15 · Hélène Dumas est choisie car elle arrive à 11:15, avant l'échéance du 03/12 à 14:40, avec un détour de 10 min (0,1 km) en position 1 de sa tournée d'une visite, alors que Romain Maillard arrive à 15:05 avec un détour de 11 min parmi 10 techniciens évalués.

### 8-client-invente ✅

Client qui n'existe pas : une seule question, puis « non » → nouveau client à la grille.

- Claude : Le Comptoir des Lilas · 93260 · Chambre froide · P1 (Chambre froide qui ne refroidit plus, avec des denrées potentiellement en jeu.)
- Client : nouveau client (confiance 0%, no_match) · machine — · contrat aucun · avant 12-01 14:40
- Affectation : Thomas Huet (E061) à 11:20 · Thomas Huet est choisi parmi 29 techniciens évalués, car il arrive à 11:20 avec un détour de 50 min (14.7 km) pour une demande P1 à traiter avant 14:40, alors que Maxime Carre arrive à 11:30 avec un détour de 46 min.

### 9-client-flou-machine-hors-contrat ✅

Client existant mal nommé et sans adresse → question ; la réponse l'identifie. La machine n'est PAS couverte par son contrat Confort : on ne doit pas lui promettre la couverture (le litige « je suis sous contrat »).

- Claude : L'Atelier des Artistes · 75008 · armoire réfrigérée de la salle · P1 (Armoire de froid à l'arrêt, avec des denrées probablement en jeu, ce qui peut entraîner une perte de produits.)
- Client : CLI-11857 (confiance 95%, name_address) · machine EQ-126530 · contrat aucun · avant 12-03 14:40
- Affectation : Maxime Dupuis (E048) à 11:15 · Maxime Dupuis est choisi pour la demande P1 car il arrive à 11:15 avec un détour de 10 min (0,0 km) en position 1 de sa tournée de 2 visites, alors que Maxime Carre, également à 11:15, impose un détour de 16 min, sur 29 techniciens évalués.

### 10-devis-p3 ✅

Demande de devis, aucune machine en panne : P3, pas d'urgence.

- Claude : Au Fournil d'Antan · 75012 · Vitrine réfrigérée · P3 (Demande de devis sans panne, le client indique que ce n'est pas urgent.)
- Client : CLI-11271 (confiance 95%, name_address) · machine — · contrat Confort · avant 12-03 14:40
- Affectation : Maxime Dupuis (E048) à 16:05 · Maxime Dupuis est retenu pour la demande P3 car il arrive à 16:05, avec un détour de 10 min (0.0 km) inséré en position 4 de sa tournée de 3 visites, contre 18 min pour Bruno Dupuis, arrivé à 11:50, parmi 29 techniciens évalués.
