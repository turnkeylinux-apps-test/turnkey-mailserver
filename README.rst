Mail Server - Mailboxes, webmail and spam filter
================================================

A complete mail server for one or more domains, made only of free software from
the Debian repositories: `Postfix`_, `Dovecot`_, `Rspamd`_, `PostfixAdmin`_ and
`Roundcube`_.

This appliance includes all the standard features in `TurnKey Core`_, and on
top of that:

- Mail server configurations:

   - Set the mail domain, the name of the server and the password of postmaster
     on first boot. New secrets are made for every installation.
   - All the programs are Debian packages, with its security updates.
   - Postfix receives and sends the mail. Users can only send with login and
     encryption, and only from their own addresses and aliases.
   - Dovecot keeps the mailboxes in /var/vmail: IMAP, quotas, server side filters
     and automatic replies (Sieve).
   - Rspamd refuses or marks spam, and signs the outgoing mail with DKIM. Marked
     messages go to Junk. It learns from the messages that users move to and from
     Junk. Unbound and Valkey work for it, reachable from this machine only.
   - PostSRSd rewrites the sender of forwarded mail, or other servers would
     refuse it.
   - PostfixAdmin, at /postfixadmin, for domains, mailboxes, aliases and quotas.
   - Roundcube webmail, with filters, automatic replies and change of password.
   - Automatic configuration of mail programs such as Thunderbird.
   - fail2ban blocks the addresses with too many failed logins.
   - Confconsole has a menu for the settings of the mail server.

- SSL support out of the box; new certificates are loaded without restart.
- `Adminer`_ administration frontend for MySQL (listening on port 12322 - uses
  SSL).
- Webmin modules for configuring Apache2, PHP, MySQL, Postfix and Dovecot.

Before going on the Internet
----------------------------

The commands below are also in Confconsole: Advanced Menu, Mail server.

1. The server needs a fixed public address, port 25 open in both directions, and
   the reverse name (PTR) of the address set by the Internet provider. Forward
   the ports 25, 80, 443, 465, 587, 993 and, for filters in mail programs, 4190.

2. Make the DNS records shown by this command, then check them::

    turnkey-mail-dns
    turnkey-mail-dns --check

3. Get a certificate for the name of the server with Confconsole, Let's Encrypt.

If the provider closes port 25 or does not set the reverse name, send the mail
through an external SMTP server::

    turnkey-mail-relay smtp.example.net:587 user@example.net
    turnkey-mail-relay --off

Do not use the email delivery of Hub services in Confconsole on this appliance:
it rewrites the senders to one address, which suits a web application and not a
mail server.

Accounts
--------

Open https://mail.example.com/postfixadmin and log in as postmaster@ your
domain. After adding a domain run ``turnkey-mail-dns`` again: it makes the DKIM
key of the new domain and shows its records.

PostfixAdmin does not delete the messages of a deleted mailbox. They stay in
/var/vmail/DOMAIN/NAME, and a new mailbox with the same name would find them:
delete that directory by hand.

Mail programs use the complete address as user name:

- IMAP: name of the server, port 993, SSL/TLS
- SMTP: name of the server, port 465, SSL/TLS (or 587, STARTTLS)

Messages can be up to 50 MB, which means attachments of about 35 MB.

Other settings
--------------

- State of the services, queue and certificate: ``turnkey-mail-status``.

- Antivirus: ``turnkey-mail-antivirus --on`` installs ClamAV. It needs about
  1.5 GB of memory more, and is off by default.

- Webmail behind a reverse proxy: ``turnkey-mail-proxy ADDRESS`` with the address
  of the proxy, or fail2ban would block the proxy instead of the visitor. The
  mail ports must reach the appliance directly.

- Spam filter: messages, scores and settings are at /rspamd, with the password of
  postmaster chosen at first boot.

- Calendars and shared files are not included: other appliances, such as
  Nextcloud, can use this server through IMAP and SMTP.

- Own settings of Dovecot go in /etc/dovecot/local.d/NAME.conf, those of Rspamd
  in /etc/rspamd/local.d.

- Backup: the mailboxes are in /var/vmail, the accounts in the database
  postfixadmin, the DKIM keys in /var/lib/rspamd/dkim.

Credentials *(passwords set at first boot)*
-------------------------------------------

-  Webmin, SSH, MySQL: username **root**
-  Adminer: username **adminer**
-  Webmail, PostfixAdmin: username **postmaster@** your mail domain
-  Rspamd: password of postmaster, no username

The choice of the components follows the mail module of `NethServer 8`_.


.. _Postfix: https://www.postfix.org/
.. _Dovecot: https://www.dovecot.org/
.. _Rspamd: https://rspamd.com/
.. _PostfixAdmin: https://github.com/postfixadmin/postfixadmin
.. _Roundcube: https://roundcube.net/
.. _TurnKey Core: https://www.turnkeylinux.org/core
.. _Adminer: https://www.adminer.org/
.. _NethServer 8: https://github.com/NethServer/ns8-mail
