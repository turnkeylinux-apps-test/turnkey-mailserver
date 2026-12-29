#!/bin/bash
# acceptance test of the mail server appliance, on a booted machine
set -euo pipefail

result=${TKL_TEST_RESULT:?}
export TKL_TEST_APP_PASS=${TKL_TEST_APP_PASS:?}
fail() { echo "mailserver: $*" >&2; exit 1; }

for unit in postfix dovecot rspamd valkey-server unbound postsrsd apache2 \
        mariadb fail2ban; do
    systemctl --quiet is-active $unit || fail "$unit not running"
    systemctl --quiet is-enabled $unit || fail "$unit not enabled"
done
systemctl --quiet is-active turnkey-mail-cert.path || fail "certificate not watched"
for hook in 20regen-mail-secrets 40mailserver; do
    grep -q "\[$hook\] successfully completed" /var/log/inithooks.log || fail "$hook"
done

# rights and secrets
grep -rq '@PASS@' /etc/postfix /etc/dovecot /etc/rspamd /etc/roundcube && fail "secrets not set"
grep -qF -- "$TKL_TEST_APP_PASS" /var/log/inithooks.log && fail "password in the log"
for file in /etc/postfix/sql/domains.cf /etc/dovecot/turnkey-sql.conf.ext \
        /etc/rspamd/override.d/worker-controller.inc /etc/roundcube/config.inc.php \
        /etc/roundcube/plugins/password/config.inc.php /etc/postsrsd.secret \
        /etc/roundcube/debian-db.php /etc/postfixadmin/dbconfig.inc.php \
        /var/lib/rspamd/dkim/*.key; do
    [[ $(stat -c %a "$file") =~ ^6[04]0$ ]] || fail "rights of $file"
done
ss -Hltn | awk '{print $4}' | grep -E ':(3306|5335|6379|10001|10002|1133[2-5])$' \
    | grep -vE '^(127\.0\.0\.1|\[::1\]):' && fail "internal port open"
ss -Hltn | awk '{print $4}' | grep -qE ':(110|995|2000|11333)$' && fail "unexpected port"
for port in 25 80 143 443 465 587 993 4190; do
    ss -Hltn | awk '{print $4}' | grep -qE "^(0\.0\.0\.0|\*|\[::\]):$port$" || fail "port $port closed"
done
# lists of the running jails
jails=$(fail2ban-client status)
for jail in postfix dovecot roundcube panel rspamd; do
    grep -q "mail-$jail" <<<"$jails" || fail "jail $jail"
done

python3 "$(dirname "$0")/mail.py"
echo ok >"$result"
