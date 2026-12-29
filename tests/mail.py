#!/usr/bin/python3
"""Mail flow, permissions and web pages of the mail server appliance

Makes a test domain with two mailboxes, and removes them at the end. Mail for
other servers goes to a small SMTP server inside this script.
"""

import base64
import email.utils
import http.cookiejar
import imaplib
import os
import re
import secrets
import smtplib
import socket
import socketserver
import ssl
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

import pymysql

PASSWORD = os.environ["TKL_TEST_APP_PASS"]
TEST = f"t{secrets.token_hex(4)}.example"
ALIAS = f"a{secrets.token_hex(4)}.example"
OUTSIDE = "outside.example"
USER_PASSWORD = secrets.token_hex(12)
ONE, TWO = f"one@{TEST}", f"two@{TEST}"
TLS = ssl._create_unverified_context()
sink = []


def run(*command, **options):
    return subprocess.run(command, text=True, check=True, capture_output=True,
                          **options).stdout.strip()


HOSTNAME = run("postconf", "-h", "myhostname")
MAIN = run("sed", "-n", "s/^SRS_DOMAIN=//p", "/etc/default/postsrsd")
# connections to this address are not from 127.0.0.0/8: like a stranger
ADDRESS = os.environ.get("TKL_TEST_ADDRESS") or run("hostname", "-I").split()[0]


def fail(text):
    sys.exit(f"mailserver: {text}")


def step(text):
    print(f"mailserver: {text}", flush=True)


def wait(function, seconds=25):
    end = time.time() + seconds
    while time.time() < end:
        value = function()
        if value:
            return value
        time.sleep(0.5)
    return None


class Sink(socketserver.StreamRequestHandler):
    """The rest of the Internet"""

    def handle(self):
        say = lambda text: self.wfile.write(text.encode() + b"\r\n")
        if self.connection is self.request:
            say("220 sink")
        sender, recipients = "", []
        while line := self.rfile.readline():
            verb = line.strip().decode(errors="replace")
            upper = verb.upper()
            if upper.startswith("MAIL FROM:"):
                sender = re.search("<(.*?)>", verb)[1]
                recipients = []
            elif upper.startswith("RCPT TO:"):
                recipients.append(re.search("<(.*?)>", verb)[1])
            elif upper == "DATA":
                say("354 go")
                body = b""
                while (data := self.rfile.readline()) not in (b".\r\n", b""):
                    body += data
                sink.append((sender, recipients, body.decode(errors="replace")))
            elif upper == "QUIT":
                say("221 bye")
                return
            say("250 ok")


class Provider(Sink):
    """An external SMTP server, with encryption and login"""

    context = None

    def handle(self):
        say = lambda text: self.wfile.write(text.encode() + b"\r\n")
        say("220 provider")
        while line := self.rfile.readline():
            verb = line.strip().decode()
            if verb.upper().startswith("EHLO"):
                say("250-provider\r\n250 " + (
                    "AUTH PLAIN" if isinstance(self.connection, ssl.SSLSocket)
                    else "STARTTLS"))
            elif verb.upper() == "STARTTLS":
                say("220 go")
                self.connection = self.context.wrap_socket(self.request,
                                                           server_side=True)
                self.rfile = self.connection.makefile("rb")
                self.wfile = self.connection.makefile("wb", 0)
            elif verb.upper().startswith("AUTH PLAIN "):
                if base64.b64decode(verb[11:]) != \
                        f"\0{ONE}\0{USER_PASSWORD}".encode():
                    say("535 wrong")
                    continue
                say("235 ok")
                return super().handle()
            elif verb.upper() == "QUIT":
                say("221 bye")
                return
            else:
                say("530 login first")


def sql(query, *values):
    with pymysql.connect(unix_socket="/run/mysqld/mysqld.sock", user="root",
                         database="postfixadmin") as database:
        with database.cursor() as cursor:
            cursor.execute(query, values)
            rows = cursor.fetchall()
        database.commit()
    return rows


def alias(address, goto):
    sql("INSERT INTO alias (address, goto, domain, created, modified, active)"
        " VALUES (%s, %s, %s, NOW(), NOW(), 1)", address, goto,
        address.split("@")[1])


def message(sender, to, text="Hello", **headers):
    lines = {"From": sender, "To": to, "Subject": f"test {secrets.token_hex(6)}",
             "Date": email.utils.formatdate(), "MIME-Version": "1.0",
             "Message-ID": f"<{secrets.token_hex(8)}@{sender.split('@')[1]}>",
             "Content-Type": "text/plain; charset=utf-8", **headers}
    content = "".join(f"{k.replace('_', '-')}: {v}\r\n" for k, v in lines.items())
    return lines["Subject"], content + "\r\n" + text + "\r\n"


def submit(user, sender, to, **headers):
    subject, content = message(sender, to, **headers)
    with smtplib.SMTP_SSL(HOSTNAME, 465, context=TLS, timeout=30) as smtp:
        smtp.login(user, USER_PASSWORD)
        smtp.sendmail(sender, [to], content)
    return subject


def stranger(sender, to, text="Hello", header_from=None, **headers):
    """Mail that comes from another server; returns the answer too"""
    subject, content = message(header_from or sender or f"x@{OUTSIDE}", to,
                               text, **headers)
    with smtplib.SMTP(ADDRESS, 25, "mx.outside.example", timeout=60) as smtp:
        try:
            smtp.sendmail(sender, [to], content)
        except smtplib.SMTPRecipientsRefused as e:
            return subject, next(iter(e.recipients.values()))[0]
        except smtplib.SMTPResponseException as e:
            return subject, e.smtp_code
    return subject, 250


def imap(user, password=USER_PASSWORD):
    box = imaplib.IMAP4_SSL(HOSTNAME, 993, ssl_context=TLS, timeout=30)
    box.login(user, password)
    return box


def arrived(user, subject, folder="INBOX", seconds=25):
    def look():
        box = imap(user)
        try:
            if box.select(folder)[0] != "OK":
                return None
            found = box.search(None, "SUBJECT", f'"{subject}"')[1][0].split()
            if not found:
                return None
            return box.fetch(found[-1], "(BODY.PEEK[])")[1][0][1].decode()
        finally:
            box.logout()
    return wait(look, seconds)


def refused(function, text):
    try:
        function()
    except (smtplib.SMTPException, imaplib.IMAP4.error):
        return
    fail(text)


class Web:
    def __init__(self):
        self.opener = urllib.request.build_opener(
            urllib.request.HTTPSHandler(context=TLS),
            urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))

    def __call__(self, path, data=None, base="https://localhost", **headers):
        data = urllib.parse.urlencode(data).encode() if data else None
        request = urllib.request.Request(base + path, data, headers)
        try:
            with self.opener.open(request, timeout=30) as answer:
                return answer.status, answer.read().decode(errors="replace"), \
                    answer.url
        except urllib.error.HTTPError as e:
            return e.code, e.read().decode(errors="replace"), e.url


def prepare():
    hashed = "{SHA512-CRYPT}" + run("openssl", "passwd", "-6", "-stdin",
                                    input=USER_PASSWORD + "\n")
    for domain in (TEST, ALIAS):
        sql("INSERT INTO domain (domain, description, transport, created,"
            " modified, active) VALUES (%s, 'test', 'virtual', NOW(), NOW(), 1)",
            domain)
    for address in (ONE, TWO):
        name = address.split("@")[0]
        sql("INSERT INTO mailbox (username, password, name, maildir, quota,"
            " local_part, domain, created, modified, active)"
            " VALUES (%s, %s, '', %s, 0, %s, %s, NOW(), NOW(), 1)",
            address, hashed, f"{TEST}/{name}/", name, TEST)
        alias(address, address)
    alias(f"both@{TEST}", f"{ONE},{TWO}")
    alias(f"away@{TEST}", f"someone@{OUTSIDE}")
    sql("INSERT INTO alias_domain (alias_domain, target_domain, created,"
        " modified, active) VALUES (%s, %s, NOW(), NOW(), 1)", ALIAS, TEST)
    run("turnkey-mail-dns", TEST)
    # greylisting would only slow down the test
    with open("/etc/rspamd/override.d/greylist.conf", "w") as fob:
        fob.write("enabled = false;\n")
    run("systemctl", "restart", "rspamd")
    port = server.server_address[1]
    run("postconf", "-e", f"transport_maps = inline:{{{OUTSIDE}=smtp:[127.0.0.1]:{port}}}")
    run("systemctl", "reload", "postfix")
    if not wait(lambda: socket.socket().connect_ex(("127.0.0.1", 11332)) == 0):
        fail("rspamd does not start")


def clean():
    run("postconf", "-X", "transport_maps")
    os.remove("/etc/rspamd/override.d/greylist.conf")
    for table, column in (("mailbox", "domain"), ("alias", "domain"),
                          ("alias_domain", "alias_domain"), ("domain", "domain")):
        sql(f"DELETE FROM {table} WHERE {column} IN (%s, %s)", TEST, ALIAS)
    run("rm", "-rf", f"/var/vmail/{TEST}",
        f"/var/lib/rspamd/dkim/{TEST}.mail.key")
    run("systemctl", "restart", "rspamd", "postfix")


def test_submission():
    step("sending with login")
    text = arrived(TWO, submit(ONE, ONE, TWO))
    if not text:
        fail("message between two mailboxes not delivered")
    if f"d={TEST}; s=mail" not in re.sub(r"\s+", " ", text):
        fail("message not signed with DKIM")
    if not arrived(ONE, submit(TWO, TWO, f"one+shop@{TEST}")):
        fail("address with +extension")
    if not arrived(ONE, submit(TWO, TWO, f"one@{ALIAS}")):
        fail("alias domain")
    subject = submit(TWO, f"both@{TEST}", f"both@{TEST}")
    if not (arrived(ONE, subject) and arrived(TWO, subject)):
        fail("alias with two members")
    refused(lambda: submit(ONE, TWO, TWO), "sent as another user")
    refused(lambda: submit(ONE, f"ceo@{OUTSIDE}", TWO), "sent as a stranger")

    with smtplib.SMTP(HOSTNAME, 587, timeout=30) as smtp:
        smtp.ehlo()
        if "auth" in smtp.esmtp_features:
            fail("login offered without encryption")
        refused(lambda: smtp.sendmail(ONE, [TWO], message(ONE, TWO)[1]),
                "submission without encryption")
        smtp.starttls(context=TLS)
        refused(lambda: smtp.sendmail(ONE, [TWO], message(ONE, TWO)[1]),
                "submission without login")
    with smtplib.SMTP(ADDRESS, 25, timeout=30) as smtp:
        smtp.starttls(context=TLS)
        smtp.ehlo()
        if "auth" in smtp.esmtp_features:
            fail("login offered on port 25")


def test_incoming():
    step("incoming mail")
    if stranger("", f"someone@{OUTSIDE}")[1] < 500:
        fail("open relay")
    for trick in (f"someone%{OUTSIDE}@{TEST}", f"nobody@{TEST}",
                  f"nobody@{ALIAS}", f"SRS0=aaaa=AA={OUTSIDE}=someone@{MAIN}"):
        if stranger("", trick)[1] < 500:
            fail(f"accepted for {trick}")
    if sink:
        fail("something went out")
    subject, code = stranger("", ONE)
    text = arrived(ONE, subject)
    if code != 250 or not text:
        fail("incoming message not delivered")
    if "X-Spam-Status:" not in text or "DKIM-Signature:" in text:
        fail("incoming message not checked, or signed")

    # the address of the sender is forged: never signed as ours
    subject, code = stranger("", TWO, header_from=ONE)
    text = arrived(TWO, subject, seconds=10) or arrived(TWO, subject, "Junk", 5)
    if text and "DKIM-Signature:" in text:
        fail("forged sender signed")

    if stranger("", ONE, "XJS*C4JDBQADN1.NSBN3*2IDNEN*GTUBE-STANDARD-ANTI-UBE"
                "-TEST-EMAIL*C.34X")[1] < 500:
        fail("spam not refused")
    subject, _ = stranger("", ONE, X_Spam="Yes")
    if not arrived(ONE, subject, "Junk"):
        fail("marked message not in Junk")


def test_forward():
    step("forwarding to another server")
    # accepted from this machine, as a message that has passed the checks
    subject, content = message(f"boss@{OUTSIDE}", f"away@{TEST}")
    with smtplib.SMTP("127.0.0.1", 25, timeout=60) as smtp:
        smtp.sendmail(f"boss@{OUTSIDE}", [f"away@{TEST}"], content)
    if not wait(lambda: any(subject in m[2] for m in sink)):
        fail("message not forwarded")
    sender, recipients, _ = next(m for m in sink if subject in m[2])
    if recipients != [f"someone@{OUTSIDE}"] or not re.fullmatch(
            rf"SRS0=.*={OUTSIDE}=boss@{re.escape(MAIN)}", sender):
        fail(f"sender of the forwarded message: {sender}")
    # what comes back goes to who had written
    subject, code = stranger("", sender)
    if code != 250 or not wait(lambda: any(
            subject in m[2] and m[1] == [f"boss@{OUTSIDE}"] for m in sink)):
        fail(f"return of a forwarded message: {code}")
    # own users keep their address
    subject = submit(ONE, ONE, f"someone@{OUTSIDE}")
    if not wait(lambda: any(subject in m[2] and m[0] == ONE for m in sink)):
        fail("address of an own user changed")


def test_filters():
    step("filters, spam training, quota")
    script = ('require ["fileinto", "mailbox"];\n'
              'if header :contains "X-List" "news" {fileinto :create "News";}\n')
    run("doveadm", "sieve", "put", "-u", TWO, "-a", "test", input=script)
    if not arrived(TWO, submit(ONE, ONE, TWO, X_List="news"), "News"):
        fail("filter of the user")

    def learned(kind):
        # "rspamc stat" shows new values only after a while
        return int(run("valkey-cli", "-s", "/run/valkey/valkey.sock", "HGET",
                       "RS", f"learns_{kind}") or 0)

    box = imap(ONE)
    subject, content = message(f"x@{OUTSIDE}", ONE, " ".join(
        secrets.token_hex(4) for _ in range(60)))
    box.append("INBOX", None, None, content.encode())
    box.select("INBOX")
    # the second move takes back what was learned with the first
    for here, there, kind in (("INBOX", "Junk", "spam"), ("Junk", "INBOX", "ham")):
        before = learned(kind)
        box.select(here)
        number = box.search(None, "SUBJECT", f'"{subject}"')[1][0].split()[-1]
        if box._simple_command("MOVE", number.decode(), there)[0] != "OK":
            fail(f"move to {there}")
        if not wait(lambda: learned(kind) == before + 1):
            fail(f"nothing learned from the move to {there}")
    box.logout()

    sql("UPDATE mailbox SET quota=20000 WHERE username=%s", TWO)
    run("doveadm", "auth", "cache", "flush")
    codes = []
    for _ in range(4):
        subject, content = message(f"x@{OUTSIDE}", TWO, "text " * 3000)
        with smtplib.SMTP("127.0.0.1", 25, timeout=60) as smtp:
            try:
                smtp.sendmail(f"x@{OUTSIDE}", [TWO], content)
                codes.append(250)
            except smtplib.SMTPRecipientsRefused as e:
                codes.append(next(iter(e.recipients.values()))[0])
        time.sleep(2)
    if 552 not in codes:
        fail(f"full mailbox accepts mail: {codes}")
    sql("UPDATE mailbox SET quota=0 WHERE username=%s", TWO)


def test_imap():
    step("mailboxes")
    refused(lambda: imap(ONE, "wrong"), "wrong password accepted")
    refused(lambda: imap("root", PASSWORD), "account of the system accepted")
    plain = imaplib.IMAP4(ADDRESS, 143, timeout=30)
    if "LOGINDISABLED" not in plain.capabilities and ADDRESS != "127.0.0.1" \
            and os.environ.get("TKL_TEST_REMOTE"):
        fail("login without encryption")
    plain.logout()
    folders = str(imap(ONE).list()[1])
    for name in ("Drafts", "Junk", "Sent", "Trash"):
        if name not in folders:
            fail(f"folder {name} missing")


def token(page):
    return re.search(r'name="_?token" value="([^"]+)"', page)[1]


def roundcube(user, password):
    web = Web()
    page = web("/")[1]
    code, page, url = web("/?_task=login", {
        "_task": "login", "_action": "login", "_token": token(page),
        "_user": user, "_pass": password})
    return web, page if "_task=mail" in url else None


def test_web():
    step("web pages")
    code, _, url = Web()("/", base="http://localhost")
    if code != 200 or not url.startswith("https://"):
        fail("HTTP not redirected")
    for base in ("http://localhost", "https://localhost/.well-known/autoconfig"):
        if f"<hostname>{HOSTNAME}</hostname>" not in \
                Web()("/mail/config-v1.1.xml", base=base)[1]:
            fail(f"automatic settings at {base}")

    if roundcube(ONE, "wrong")[1]:
        fail("webmail: wrong password accepted")
    web, page = roundcube(ONE, USER_PASSWORD)
    if not page:
        fail("webmail login")
    request = re.search(r'"request_token":"([^"]+)"', page)[1]
    code, page, _ = web("/?_task=settings&_action=plugin.managesieve-vacation")
    if code != 200 or "vacation_status" not in page:
        fail("webmail: vacation page")
    new = secrets.token_hex(10)
    page = web("/?_task=settings&_action=plugin.password-save", {
        "_token": request, "_curpasswd": USER_PASSWORD, "_newpasswd": new,
        "_confpasswd": new})[1]
    box = imap(ONE, new)
    box.logout()
    # back to the first one, for the tests that follow
    page = web("/?_task=settings&_action=plugin.password-save", {
        "_token": request, "_curpasswd": new, "_newpasswd": USER_PASSWORD,
        "_confpasswd": USER_PASSWORD})[1]
    imap(ONE).logout()

    web = Web()
    for page in ("setup", "upgrade", "xmlrpc"):
        if web(f"/postfixadmin/{page}.php")[0] != 403:
            fail(f"{page}.php of PostfixAdmin open")
    login = {"fUsername": f"postmaster@{MAIN}", "fPassword": PASSWORD,
             "lang": "en", "submit": "Login",
             "token": token(web("/postfixadmin/login.php")[1])}
    if "main.php" not in web("/postfixadmin/login.php", login)[2]:
        fail("PostfixAdmin login")
    page = web("/postfixadmin/edit.php?table=mailbox&domain=" + TEST)[1]
    form = {"table": "mailbox", "token": token(page), "submit": "Add",
            "value[local_part]": "three", "value[domain]": TEST,
            "value[password]": USER_PASSWORD, "value[password2]": USER_PASSWORD,
            "value[name]": "Three", "value[quota]": "5", "value[active]": "1",
            "value[welcome_mail]": "1"}
    web("/postfixadmin/edit.php?table=mailbox", form)
    three = f"three@{TEST}"
    if sql("SELECT quota FROM mailbox WHERE username=%s", three) != ((5242880,),):
        fail("mailbox not created by PostfixAdmin")
    if not arrived(three, "Welcome"):
        fail("welcome message of a new mailbox")
    if "5M" not in run("doveadm", "-f", "tab", "quota", "get", "-u", three) and \
            "5120" not in run("doveadm", "-f", "tab", "quota", "get", "-u", three):
        fail("quota set in PostfixAdmin not used")

    web = Web()
    if web("/rspamd/stat")[0] not in (401, 403) \
            or web("/rspamd/stat", Password="wrong")[0] not in (401, 403):
        fail("Rspamd open without password")
    if web("/rspamd/stat", Password=PASSWORD)[0] != 200:
        fail("password of Rspamd")
    if "Rspamd" not in web("/rspamd/")[1]:
        fail("page of Rspamd")


def test_system():
    step("mail of the system")
    subject = f"system {secrets.token_hex(6)}"
    run("mail", "-s", subject, TWO, input="from cron\n")
    if not arrived(TWO, subject):
        fail("mail of the system not delivered")


def test_blocking():
    step("failed logins seen by fail2ban")
    # addresses of this machine are never blocked, but fail2ban writes that it
    # has seen them
    def seen():
        with open("/var/log/fail2ban.log") as fob:
            return set(re.findall(r"\[mail-(\w+)\] Ignore ", fob.read()[size:]))

    size = os.path.getsize("/var/log/fail2ban.log")
    refused(lambda: imap(ONE, "wrong"), "wrong password accepted")
    with smtplib.SMTP_SSL(HOSTNAME, 465, context=TLS, timeout=30) as smtp:
        refused(lambda: smtp.login(ONE, "wrong"), "wrong password accepted")
    roundcube(ONE, "wrong")
    Web()("/rspamd/auth", Password="wrong")
    web = Web()
    web("/postfixadmin/login.php", {
        "fUsername": ONE, "fPassword": "wrong", "lang": "en",
        "submit": "Login",
        "token": token(web("/postfixadmin/login.php")[1])})
    jails = {"postfix", "dovecot", "roundcube", "panel", "rspamd"}
    if not wait(lambda: seen() >= jails):
        fail(f"failed logins not seen by the jails {jails - seen()}")


class Screens:
    """Stands for the screens of Confconsole: answers given in advance"""

    width = 65

    def __init__(self):
        self.answers, self.shown = [], []

    def ask(self, kind, *content):
        self.shown.append(str(content))
        if not self.answers or self.answers[0][0] != kind:
            fail(f"menu: unexpected {kind}: {content}, answers: {self.answers}")
        return self.answers.pop(0)[1]

    def menu(self, title, text, choices):
        code, choice = self.ask("menu", title, text, choices)
        if code == "ok" and choice not in dict(choices):
            fail(f"menu: {choice} not in {title}")
        return code, choice

    def form(self, title, text, fields, **options):
        return self.ask("form", title, text, fields)

    def inputbox(self, title, text, init="", **options):
        return self.ask("inputbox", title, text, init)

    def passwordbox(self, title, text):
        return self.ask("passwordbox", title, text)

    def yesno(self, text, **options):
        return self.ask("yesno", text)

    def msgbox(self, title, text, **options):
        self.shown.append(text)

    def scrollbox(self, title, text):
        self.shown.append(text)

    def infobox(self, text):
        pass


def test_menu():
    step("menu Mail server of Confconsole")
    sys.path.insert(0, "/usr/lib/confconsole")
    import plugin
    root = "/usr/lib/confconsole/plugins.d"
    screens = Screens()
    names = {"console": screens, "eventManager": plugin.EventManager()}
    manager = plugin.PluginManager(root, names)
    manager.updateGlobals(names)
    entries = manager.path_map[f"{root}/Mail_server"].selectable()
    if len(entries) != 5:
        fail(f"menu: {len(entries)} entries")

    def use(name, expected, *answers):
        screens.answers, screens.shown = list(answers), []
        manager.path_map[f"{root}/Mail_server/{name}.py"].run()
        if screens.answers:
            fail(f"menu {name}: not asked: {screens.answers}")
        if expected not in "\n".join(screens.shown):
            fail(f"menu {name}: '{expected}' not in {screens.shown}")

    back = ("menu", ("cancel", ""))
    use("status", "[ok] postfix")
    if "[no]" in screens.shown[-1]:
        fail(f"menu status: {screens.shown[-1]}")
    use("dns", "v=DKIM1", ("menu", ("ok", "Show")), back)

    before = run("postconf", "-n")
    if run("turnkey-mail-relay", "--status") == "off":
        with tempfile.TemporaryDirectory() as work:
            cert = f"{work}/cert.pem"
            run("openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes",
                "-subj", "/CN=localhost", "-days", "2", "-keyout",
                f"{work}/key.pem", "-out", cert, "-addext",
                "subjectAltName=DNS:localhost")
            os.chmod(work, 0o755)
            os.environ["SSL_CERT_FILE"] = cert
            Provider.context = ssl.create_default_context(ssl.Purpose.CLIENT_AUTH)
            Provider.context.load_cert_chain(cert, f"{work}/key.pem")
            provider = socketserver.ThreadingTCPServer(("127.0.0.1", 0), Provider)
            provider.daemon_threads = True
            threading.Thread(target=provider.serve_forever, daemon=True).start()
            port = str(provider.server_address[1])
            form = ("form", ("ok", ["localhost", port, ONE]))
            choose = ("menu", ("ok", "Server"))
            use("relay", "Not saved", choose, form,
                ("passwordbox", ("ok", "wrong")), ("form", ("cancel", [])), back)
            if run("postconf", "-n") != before:
                fail("menu relay: a wrong password changes Postfix")
            use("relay", f"sent through [localhost]:{port}", choose, form,
                ("passwordbox", ("ok", USER_PASSWORD)), back)
            # for the test only: its certificate, and a name that is not in DNS
            set_before = run("postconf", "smtp_tls_CAfile")
            run("postconf", "-e", f"smtp_tls_CAfile = {cert}",
                "smtp_host_lookup = native")
            run("systemctl", "restart", "postfix")
            subject = submit(ONE, ONE, "someone@relayed.example")
            went = wait(lambda: any(subject in m[2] for m in sink))
            run("postconf", "-e", set_before)
            run("postconf", "-X", "smtp_host_lookup")
            use("relay", "sent directly", ("menu", ("ok", "Direct")), back)
            provider.shutdown()
        if not went:
            fail("message not sent through the external server")
        if run("postconf", "-n") != before or os.path.exists("/etc/postfix/sasl_passwd"):
            fail("menu relay: Postfix not as before")
        # with the email of the TurnKey Hub the command changes nothing
        maps = "smtp_sasl_password_maps"
        run("postconf", "-e", f"{maps} = hash:/etc/postfix/turnkey-mail-0.sasl")
        use("relay", "Hub services", ("menu", ("ok", "Server")),
            ("form", ("ok", ["localhost", "587", ONE])),
            ("passwordbox", ("ok", "any")), ("form", ("cancel", [])), back)
        run("postconf", "-X", maps)

    if run("turnkey-mail-proxy", "--status") == "off":
        use("proxy", "not an IP address", ("inputbox", ("ok", "proxy")),
            ("inputbox", ("ok", "192.0.2.80 192.0.2.81")))
        if run("turnkey-mail-proxy", "--status").split() != ["192.0.2.80", "192.0.2.81"]:
            fail("menu proxy: not saved")
        use("proxy", "192.0.2.80 192.0.2.81", ("inputbox", ("ok", "")))
        if run("turnkey-mail-proxy", "--status") != "off":
            fail("menu proxy: not removed")
    use("antivirus", "The antivirus is", ("yesno", "cancel"))


server = socketserver.ThreadingTCPServer(("127.0.0.1", 0), Sink)
server.daemon_threads = True
threading.Thread(target=server.serve_forever, daemon=True).start()
# the names of this machine, also where the DNS does not know them yet
real = socket.getaddrinfo
socket.getaddrinfo = lambda host, *rest, **options: real(
    "127.0.0.1" if host == HOSTNAME else host, *rest, **options)
prepare()
try:
    for name in sys.argv[1:] or ("imap", "submission", "incoming", "forward",
                                 "filters", "web", "system", "blocking",
                                 "menu"):
        globals()[f"test_{name}"]()
finally:
    clean()
step("all tests passed")
