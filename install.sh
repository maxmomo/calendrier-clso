#!/bin/bash
# Installe ou met à jour le calendrier CLSO, à part des autres sites du serveur.
# Usage : sudo bash install.sh
set -euo pipefail
[ "$(id -u)" = 0 ] || { echo "Lance : sudo bash install.sh"; exit 1; }
cd "$(dirname "$0")"
DOM=calendrier-clso.fr; PORT=8127
python3 -c 'import sys; sys.exit(sys.version_info < (3,9))' || { echo "Il faut Python 3.9 ou plus récent."; exit 1; }
command -v nginx >/dev/null || { echo "nginx est introuvable sur ce serveur."; exit 1; }
if ! systemctl is-active -q clso && ss -ltn | grep -q ":$PORT "; then echo "Le port $PORT est déjà pris. Rien n'a été modifié."; exit 1; fi

id clso >/dev/null 2>&1 || useradd --system --home /var/lib/clso --shell /usr/sbin/nologin clso
install -d -m 755 /opt/clso /opt/clso/public
install -d -m 700 -o clso -g clso /var/lib/clso /var/lib/clso/sauvegardes
install -m 644 server.py events.json /opt/clso/
install -m 644 public/* /opt/clso/public/

if [ ! -f /etc/clso.env ]; then
  read -rp "Ton email (tu seras admin) : " ADMIN
  umask 077
  cat > /etc/clso.env <<EOF
SITE_URL=https://$DOM
PORT=$PORT
DB_PATH=/var/lib/clso/clso.db
# Admins permanents, séparés par des virgules
ADMIN_EMAILS=$ADMIN
# Emails d'alerte, facultatifs : rien n'est envoyé tant que SMTP_HOST est vide
SMTP_HOST=
SMTP_PORT=587
SMTP_USER=
SMTP_PASS=
MAIL_FROM="CLSO <calendrier@$DOM>"
EOF
  umask 022
fi

cat > /etc/systemd/system/clso.service <<EOF
[Unit]
Description=Calendrier CLSO
After=network-online.target
[Service]
User=clso
EnvironmentFile=/etc/clso.env
ExecStart=/usr/bin/python3 /opt/clso/server.py
Restart=always
RestartSec=3
NoNewPrivileges=yes
ProtectSystem=strict
ProtectHome=yes
PrivateTmp=yes
ReadWritePaths=/var/lib/clso
[Install]
WantedBy=multi-user.target
EOF
cat > /etc/cron.d/clso <<'EOF'
# Sauvegarde chaque nuit, gardée 14 jours
17 3 * * * clso python3 -c "import sqlite3,time;s=sqlite3.connect('/var/lib/clso/clso.db');d=sqlite3.connect('/var/lib/clso/sauvegardes/'+time.strftime('\%Y-\%m-\%d')+'.db');s.backup(d)" && find /var/lib/clso/sauvegardes -name '*.db' -mtime +13 -delete
EOF
chmod 644 /etc/cron.d/clso
systemctl daemon-reload; systemctl enable -q clso; systemctl restart clso; sleep 2
systemctl is-active -q clso || { journalctl -u clso -n 20 --no-pager; exit 1; }

# Chargé en dernier : le site déjà en place reste celui par défaut de nginx
CONF=/etc/nginx/sites-enabled/zz-clso.conf
[ -d /etc/nginx/sites-enabled ] || CONF=/etc/nginx/conf.d/zz-clso.conf
if [ ! -f $CONF ]; then
  cat > $CONF <<EOF
server {
    listen 80;
    server_name $DOM www.$DOM;
    client_max_body_size 2m;
    location / {
        proxy_pass http://127.0.0.1:$PORT;
        proxy_set_header Host \$host;
        proxy_set_header X-Real-IP \$remote_addr;
    }
}
EOF
  if ! nginx -t; then rm $CONF; echo "nginx refuse la configuration : je l'ai retirée, tes autres sites ne sont pas touchés."; exit 1; fi
  systemctl reload nginx
fi
ls /etc/letsencrypt/live/$DOM >/dev/null 2>&1 || echo "Reste le HTTPS : certbot --nginx -d $DOM"
echo "Installé."
echo "Code club, à donner aux membres : $(cd /tmp && runuser -u clso -- env DB_PATH=/var/lib/clso/clso.db /usr/bin/python3 /opt/clso/server.py code)"
