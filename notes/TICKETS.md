# Tickets : du mail du client à la facture envoyée

Plan de développement validé le 19 décembre 2026 (équipe PHU). Chaque ticket est une issue GitHub (numéro identique).
Le détail de chaque ticket (à faire, c'est fait quand) est dans son issue.

## Le flux

```mermaid
flowchart TD
    CEO(["CEO / client<br/>envoie un mail, ou scanne le QR code"])
    BRAIN[("BRAIN<br/>clients, parc, contrats, historique,<br/>planning, stock, règles de facturation")]

    subgraph PIERRE["PIERRE : du mail au technicien"]
        T3["3 · Boîte mail de démo<br/>surveillance en continu"]:::auto
        T7["7 · Lecture du mail<br/>établissement, adresse, machine décrite,<br/>symptôme, pièces probables, priorité P1-P3"]:::ia
        T6["6 · Mail : Êtes-vous déjà client ?<br/>puis lecture de la réponse"]:::ia
        NEW["Nouveau client<br/>sans contrat"]:::auto
        TK[/"TICKET"/]:::data
        T8["8 · Choix du technicien<br/>insertion dans les tournées du 1er déc."]:::opt
        T8B["8 · Justification<br/>en français"]:::ia
        AF[/"AFFECTATION"/]:::data
        T9["9 · Mail de confirmation<br/>avec l'heure d'arrivée"]:::auto
    end

    subgraph THOMAS["THOMAS : brain, technicien, facture"]
        T4["4 · Reconnaître le client<br/>nom, adresse, téléphone, SIRET"]:::auto
        T5["5 · Retrouver la machine<br/>dans le parc du client"]:::auto
        T11["11 · Écran du technicien<br/>sa journée + le brief"]:::auto
        T12["12 · Dictée du compte rendu<br/>dans le navigateur"]:::ia
        T13["13 · Extraction des 4 infos<br/>machine, temps, pièces, issue"]:::ia
        T14["14 · Le technicien<br/>valide les 4 infos"]:::hum
        CR[/"COMPTE RENDU"/]:::data
        T15["15 · Calcul de la facture<br/>contrat + grille + catalogue"]:::auto
        FA[/"FACTURE"/]:::data
        T16["16 · Facture PDF envoyée<br/>à l'expéditeur"]:::auto
        T17["17 · Visite enregistrée<br/>dans le brain"]:::auto
    end

    CEO --> T3 --> T7 --> T4
    T4 -- "client trouvé" --> T5 --> TK
    T4 -- "introuvable" --> T6
    T6 -- "question" --> CEO
    T6 -- "déjà client" --> T4
    T6 -- "nouveau client" --> NEW --> TK
    TK --> T8 --> T8B --> AF
    AF --> T9 -- "mail" --> CEO
    AF --> T11 --> T12 --> T13
    T13 -- "info manquante" --> T12
    T13 --> T14 --> CR
    CR --> T15 --> FA --> T16 -- "mail + PDF" --> CEO
    CR --> T17 --> BRAIN

    BRAIN -.-> T4
    BRAIN -.-> T5
    BRAIN -.-> T8
    BRAIN -.-> T11
    BRAIN -.-> T15

    classDef ia fill:#f3e8ff,stroke:#7c3aed,color:#3b0764
    classDef auto fill:#e0f2fe,stroke:#0284c7,color:#0c4a6e
    classDef opt fill:#fef3c7,stroke:#d97706,color:#78350f
    classDef hum fill:#dcfce7,stroke:#16a34a,color:#14532d
    classDef data fill:#ffffff,stroke:#334155,stroke-dasharray:4 3,color:#0f172a
```

Violet : IA (Claude, ou la dictée du navigateur). Bleu : automatisation (code). Orange : optimiseur de tournées. Vert : validation
humaine. Pointillés : documents échangés, et lectures dans le brain. L'IA ne sert qu'à comprendre ou écrire du français ; tout ce qui
touche à l'argent et aux décisions est calculé.

**Décisions prises :**
- Le CEO écrit depuis sa propre adresse, comme un client existant, pour un problème nouveau : on reconnaît le client d'après le contenu
  du mail.
- On part du principe que le mail contient toutes les infos. Une seule question possible : « êtes-vous déjà client ? », si on ne trouve
  pas le client.
- Journée simulée du 1er décembre 2026, affichée à l'écran.
- Le technicien valide lui-même les 4 infos de facturation (machine, temps, pièces avec référence, issue) ; la facture part ensuite.
- Client de répétition et du QR code : Marché Express `CLI-11016`, machine à glaçons Glacéo `EQ-116207`, aucun contrat.

## Les tickets

| Issue | Ticket | Type | Priorité | Qui | Fichiers | Dépend de |
|---|---|---|---|---|---|---|
| [#1](https://github.com/pierre-phu/kaoly-hackathon/issues/1) | Valider les formats d'échange (ticket, affectation, compte rendu, facture) | Socle | Cœur | Pierre + Thomas | `src/van/models.py` (commun) | aucune |
| [#2](https://github.com/pierre-phu/kaoly-hackathon/issues/2) | Service unique qui embarque le brain, /health, déploiement Railway | Socle | Cœur | Pierre | `src/van/server.py`, `Dockerfile`, `railway.json`, `deploy/` | 1 |
| [#3](https://github.com/pierre-phu/kaoly-hackathon/issues/3) | Boîte mail de démo + QR code + surveillance de la boîte | Autom. | Cœur | Pierre | `src/van/intake.py` | 2 |
| [#4](https://github.com/pierre-phu/kaoly-hackathon/issues/4) | Reconnaître le client d'après le contenu du mail | Autom. | Cœur | Thomas | `src/brain/` | 1 |
| [#5](https://github.com/pierre-phu/kaoly-hackathon/issues/5) | Retrouver la machine dans le parc du client | Autom. | Cœur | Thomas | `src/brain/` | 1, 4 |
| [#6](https://github.com/pierre-phu/kaoly-hackathon/issues/6) | Client introuvable : mail « êtes-vous déjà client ? » | IA + Autom. | Cœur | Pierre | `src/van/intake.py` | 3, 4 |
| [#7](https://github.com/pierre-phu/kaoly-hackathon/issues/7) | Mail → ticket : extraction par Claude + priorité + heure limite | IA + Autom. | Cœur | Pierre | `src/van/intake.py` | 1, 3 |
| [#8](https://github.com/pierre-phu/kaoly-hackathon/issues/8) | Choix du technicien et insertion dans les tournées du 1er décembre | Optimiseur + IA | Cœur | Pierre | `src/van/routing.py` | 1, 7 |
| [#9](https://github.com/pierre-phu/kaoly-hackathon/issues/9) | Mail de confirmation à l'expéditeur avec l'heure d'arrivée | Autom. | Cœur | Pierre | `src/van/intake.py` | 3, 8 |
| [#10](https://github.com/pierre-phu/kaoly-hackathon/issues/10) | Bandeau « journée simulée du 1er décembre » | Autom. | Cœur | Pierre | `src/van/server.py` | 2 |
| [#11](https://github.com/pierre-phu/kaoly-hackathon/issues/11) | Écran du technicien sur téléphone : sa journée + le brief | Autom. | Cœur | Thomas | `src/van/tech.py`, `web/tech.html` | 1 |
| [#12](https://github.com/pierre-phu/kaoly-hackathon/issues/12) | Dictée du compte rendu dans le navigateur | IA | Cœur | Thomas | `web/tech.html` | 11 |
| [#13](https://github.com/pierre-phu/kaoly-hackathon/issues/13) | Extraction des 4 infos de facturation par Claude | IA | Cœur | Thomas | `src/van/tech.py` | 12 |
| [#14](https://github.com/pierre-phu/kaoly-hackathon/issues/14) | Le technicien valide les 4 infos à la main | Humain | Cœur | Thomas | `web/tech.html`, `src/van/tech.py` | 13 |
| [#15](https://github.com/pierre-phu/kaoly-hackathon/issues/15) | Calcul de la facture : contrat + grille + catalogue | Autom. | Cœur | Thomas | `src/van/billing.py` | 1 |
| [#16](https://github.com/pierre-phu/kaoly-hackathon/issues/16) | Facture PDF envoyée à l'expéditeur | Autom. | Cœur | Thomas | `src/van/billing.py` | 14, 15 |
| [#17](https://github.com/pierre-phu/kaoly-hackathon/issues/17) | Enregistrer la visite dans le brain | Autom. | Cœur | Thomas | `src/van/tech.py` | 14 |
| [#18](https://github.com/pierre-phu/kaoly-hackathon/issues/18) | Tester avec 5 à 10 mails écrits « comme le CEO » | Test | Cœur | Pierre + Thomas | `notes/` (jeu de mails de test) | 4 à 17 |
| [#19](https://github.com/pierre-phu/kaoly-hackathon/issues/19) | Écran du planificateur : carte avant/après, fil en direct | Autom. | Bonus | À voir | à définir avec le propriétaire | 8 |
| [#20](https://github.com/pierre-phu/kaoly-hackathon/issues/20) | Suites après la visite : contrat, garantie, contrôle d'étanchéité | Autom. | Bonus | Thomas | `src/van/billing.py`, `src/brain/` | 15 |
| [#21](https://github.com/pierre-phu/kaoly-hackathon/issues/21) | Retour planifié quand une pièce est à commander | Optimiseur + Autom. | Bonus | Pierre | `src/van/routing.py` | 8, 14 |
| [#22](https://github.com/pierre-phu/kaoly-hackathon/issues/22) | README + schéma d'orchestration IA | Rendu | Cœur | Thomas | `README.md` | aucune |
| [#23](https://github.com/pierre-phu/kaoly-hackathon/issues/23) | Vidéo de démo + pitch de 3 minutes | Rendu | Cœur | Thomas | `README.md` | fin de la chaîne |
| [#24](https://github.com/pierre-phu/kaoly-hackathon/issues/24) | Contrôles de 17h et soumission sur BuilderBase | Rendu | Cœur | Pierre + Thomas | — | tout |

## Règles pour fusionner sans conflit

- **Chacun ses fichiers** (colonne « Fichiers »). Pierre : `src/van/intake.py`, `routing.py`, `server.py`, `Dockerfile`,
  `railway.json`, `deploy/`, `.env.example`. Thomas : `src/van/tech.py`, `billing.py`, `web/tech.html`, `src/brain/`, `docs/brain.md`,
  `README.md`.
- **Fichiers communs :**
  - `src/van/models.py` (formats d'échange) : écrit ensemble au ticket 1, modifié ensuite seulement en prévenant l'autre.
  - `server.py` : Thomas regroupe ses routes dans un routeur (`src/van/tech.py`) ; Pierre l'inclut une fois, en une ligne.
  - `pyproject.toml` et `uv.lock` : Pierre seul. Une dépendance manque ? On la lui demande.
  - `notes/WORKBOARD.md` : chacun n'édite que sa section.
- **Git :** une branche par ticket (`pierre/7-lecture-mail`, `thomas/4-client`), `git pull --rebase origin main` avant de commencer et
  avant de fusionner, fusion dans `main` dès qu'un ticket marche.
