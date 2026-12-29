# The web interface always asks the password: behind Apache every visitor comes
# from this machine. The socket is for Dovecot.
bind_socket = ["127.0.0.1:11334", "/run/rspamd/controller.sock mode=0660 owner=_rspamd group=maillearn"];
secure_ip = [];
password = "@PASS@";
enable_password = "@PASS@";
