# Calendrier CLSO

Un seul programme Python, sans rien à installer en plus. Il est à part de pronoVelo : son utilisateur, son dossier, sa base.

## Installer

1. Achète `calendrier-clso.fr`, puis crée chez le vendeur un enregistrement DNS **A** vers l'adresse IP du serveur.
2. Sur le serveur : `git clone git@github.com:maxmomo/calendrier-clso.git`, puis `cd calendrier-clso` et `sudo bash install.sh`. Le dépôt est privé, il faut donc d'abord une clé de déploiement (GitHub > Settings > Deploy keys, en lecture seule). Le script demande ton email : ce sera le premier admin.
3. Quand le DNS répond, active le HTTPS : `sudo certbot --nginx -d calendrier-clso.fr`. La connexion ne marche qu'en HTTPS.
4. Ouvre https://calendrier-clso.fr et connecte-toi. Tant que les emails ne sont pas réglés, ton code s'affiche avec `sudo journalctl -u clso -n 20`.

## Régler les emails

1. Ouvre un compte d'envoi (Brevo, par exemple) et valide le domaine `calendrier-clso.fr` avec les enregistrements DNS qu'il donne.
2. Remplis les lignes `SMTP_` dans `/etc/clso.env`, puis : `sudo systemctl restart clso`.

Hetzner bloque souvent les ports 25 et 465 : garde le port 587.

## Au quotidien

- Mettre à jour : `git pull`, puis `sudo bash install.sh`. Les données et les réglages restent.
- Voir les erreurs : `sudo journalctl -u clso -n 50`
- Sauvegardes : chaque nuit dans `/var/lib/clso/sauvegardes`, gardées 14 jours, sur le même serveur. Copies-en une ailleurs de temps en temps.

## Fichiers

- `server.py` : le serveur
- `events.json` : les 193 dates du fichier Excel, chargées au premier lancement seulement
- `public/` : les pages
- `test.py` : les tests (demande Playwright)
