#!/usr/bin/python3
"""Set mail domain, name of the server and password of postmaster

The account postmaster@DOMAIN is the first mailbox and the administrator of
PostfixAdmin. The same password opens the web interface of Rspamd.

Option:
    --pass=      unless provided, will ask interactively
    --domain=    unless provided, will ask interactively
                 DEFAULT=example.com
    --hostname=  unless provided, will ask interactively
                 DEFAULT=mail.DOMAIN
"""

import contextlib
import getopt
import os
import pty
import re
import subprocess
import sys

import pymysql
from libinithooks import inithooks_cache
from libinithooks.dialog_wrapper import Dialog

DEFAULT_DOMAIN = "example.com"
NAME = r"[a-z0-9]([a-z0-9-]*[a-z0-9])?(\.[a-z0-9]([a-z0-9-]*[a-z0-9])?)+"
RSPAMD = "/etc/rspamd/override.d/worker-controller.inc"
DKIM = "/var/lib/rspamd/dkim"
SERVICES = ["postsrsd", "postfix", "dovecot", "rspamd"]


def usage(s=None):
    if s:
        print("Error:", s, file=sys.stderr)
    print(f"Syntax: {sys.argv[0]} [options]", file=sys.stderr)
    print(__doc__, file=sys.stderr)
    sys.exit(1)


def edit(path, *changes):
    """Each change is a pattern for a whole line and its new text"""
    with open(path) as fob:
        content = fob.read()
    for pattern, line in changes:
        content, count = re.subn(rf"(?m)^{pattern}$", lambda _: line, content)
        if not count:
            sys.exit(f"Error: {pattern} not found in {path}")
    with open(path, "w") as fob:
        fob.write(content)


def crypt(password):
    return "{SHA512-CRYPT}" + subprocess.run(
        ["openssl", "passwd", "-6", "-stdin"], input=password + "\n",
        text=True, stdout=subprocess.PIPE, check=True).stdout.strip()


def rspamd_hash(password):
    """rspamadm only reads from a terminal, and on the command line the
    password would be visible"""
    pid, terminal = pty.fork()
    if pid == 0:
        os.execv("/usr/bin/rspamadm", ["rspamadm", "pw", "--encrypt"])
    output = b""
    sent = False
    while True:
        try:
            data = os.read(terminal, 1024)
        except OSError:
            break
        if not data:
            break
        output += data
        if not sent and b":" in output:
            os.write(terminal, password.encode() + b"\n")
            sent = True
    os.close(terminal)
    os.waitpid(pid, 0)
    match = re.search(rb"\$\d\$\w+\$\w+", output)
    if not match:
        sys.exit("Error: rspamadm did not make the password")
    return match[0].decode()


def set_accounts(domain, password):
    account = f"postmaster@{domain}"
    hashed = crypt(password)
    database = pymysql.connect(unix_socket="/run/mysqld/mysqld.sock",
                               user="root", database="postfixadmin")
    with database, database.cursor() as cursor:
        cursor.execute("""INSERT INTO domain
            (domain, description, aliases, mailboxes, maxquota, quota,
             transport, backupmx, created, modified, active)
            VALUES (%s, '', 0, 0, 0, 0, 'virtual', 0, NOW(), NOW(), 1)
            ON DUPLICATE KEY UPDATE active=1""", (domain,))
        cursor.execute("""INSERT INTO mailbox
            (username, password, name, maildir, quota, local_part, domain,
             created, modified, active)
            VALUES (%s, %s, 'Postmaster', %s, 0, 'postmaster', %s,
                    NOW(), NOW(), 1)
            ON DUPLICATE KEY UPDATE password=VALUES(password), active=1,
                modified=NOW()""",
                       (account, hashed, f"{domain}/postmaster/", domain))
        for name in ("postmaster", "abuse", "hostmaster", "webmaster"):
            cursor.execute("""INSERT IGNORE INTO alias
                (address, goto, domain, created, modified, active)
                VALUES (%s, %s, %s, NOW(), NOW(), 1)""",
                           (f"{name}@{domain}", account, domain))
        cursor.execute("""INSERT INTO admin
            (username, password, superadmin, created, modified, active)
            VALUES (%s, %s, 1, NOW(), NOW(), 1)
            ON DUPLICATE KEY UPDATE password=VALUES(password), superadmin=1,
                active=1, modified=NOW()""", (account, hashed))
        cursor.execute("DELETE FROM domain_admins WHERE username=%s",
                       (account,))
        cursor.execute("""INSERT INTO domain_admins
            (username, domain, created, active)
            VALUES (%s, 'ALL', NOW(), 1)""", (account,))

        # the example is not left behind once there is a real domain
        if domain != DEFAULT_DOMAIN:
            cursor.execute("""SELECT COUNT(*) FROM mailbox WHERE domain=%s
                AND local_part<>'postmaster'""", (DEFAULT_DOMAIN,))
            if cursor.fetchone()[0] == 0:
                for table in ("alias", "mailbox", "domain"):
                    cursor.execute(f"DELETE FROM {table} WHERE domain=%s",
                                   (DEFAULT_DOMAIN,))
                for table in ("admin", "domain_admins"):
                    cursor.execute(f"DELETE FROM {table} WHERE username=%s",
                                   (f"postmaster@{DEFAULT_DOMAIN}",))
                with contextlib.suppress(FileNotFoundError):
                    os.remove(f"{DKIM}/{DEFAULT_DOMAIN}.mail.key")
        database.commit()


def set_config(domain, hostname, password):
    subprocess.run(["postconf", "-e", f"myhostname = {hostname}"], check=True)
    with open("/etc/mailname", "w") as fob:
        fob.write(hostname + "\n")
    edit("/etc/default/postsrsd",
         ("SRS_DOMAIN=.*", f"SRS_DOMAIN={domain}"),
         ("SRS_EXCLUDE_DOMAINS=.*", f"SRS_EXCLUDE_DOMAINS={hostname}"))
    edit("/etc/roundcube/config.inc.php",
         (r"\$config\['username_domain'\] = .*",
          f"$config['username_domain'] = '{domain}';"))
    edit("/var/www/autoconfig/mail/config-v1.1.xml",
         (" *<hostname>.*</hostname>",
          f"      <hostname>{hostname}</hostname>"))
    path = "/etc/postfixadmin/config.local.php"
    with open(path) as fob:
        content = fob.read()
    content = re.sub(r"'postmaster@[^']*'", f"'postmaster@{domain}'", content)
    with open(path, "w") as fob:
        fob.write(content)
    hashed = rspamd_hash(password)
    edit(RSPAMD, ("password = .*", f'password = "{hashed}";'),
         ("enable_password = .*", f'enable_password = "{hashed}";'))


def main():
    try:
        opts, _ = getopt.gnu_getopt(
            sys.argv[1:], "h", ["help", "pass=", "domain=", "hostname="])
    except getopt.GetoptError as e:
        usage(e)

    password = os.environ.pop("APP_PASS", "")
    domain = hostname = ""
    for opt, val in opts:
        if opt in ("-h", "--help"):
            usage()
        elif opt == "--pass":
            password = val
        elif opt == "--domain":
            domain = val
        elif opt == "--hostname":
            hostname = val

    dialog = Dialog("TurnKey Linux - First boot configuration")

    if not domain:
        domain = dialog.get_input(
            "Mail domain",
            "Enter the domain of the mail addresses: the part after @.\n\n"
            "More domains can be added later in PostfixAdmin.",
            inithooks_cache.read("APP_DOMAIN") or DEFAULT_DOMAIN)
    if domain == "DEFAULT":
        domain = DEFAULT_DOMAIN
    domain = domain.strip().lower().removeprefix("@")
    if len(domain) > 200 or not re.fullmatch(NAME, domain):
        usage("invalid domain")

    if not hostname:
        hostname = dialog.get_input(
            "Name of the mail server",
            "Enter the full name of this server on the Internet. It must be"
            " different from the mail domain.\n\nMail programs connect to it"
            " and the MX record points to it.", f"mail.{domain}")
    if hostname == "DEFAULT":
        hostname = f"mail.{domain}"
    hostname = hostname.strip().lower()
    if len(hostname) > 200 or not re.fullmatch(NAME, hostname):
        usage("invalid hostname")
    if hostname == domain:
        usage("the name of the server must be different from the mail domain")

    if not password:
        password = dialog.get_password(
            "Postmaster password",
            f"Enter new password for postmaster@{domain}: first mailbox and"
            " administrator of PostfixAdmin. It is also the password of the"
            " Rspamd web interface.", pass_req=8)

    inithooks_cache.write("APP_DOMAIN", domain)
    inithooks_cache.write("APP_HOSTNAME", hostname)

    set_accounts(domain, password)
    set_config(domain, hostname, password)
    subprocess.run(["/usr/local/sbin/turnkey-mail-dns", domain],
                   stdout=subprocess.DEVNULL, check=True)
    subprocess.run(["systemctl", "restart", *SERVICES], check=True)


if __name__ == "__main__":
    main()
