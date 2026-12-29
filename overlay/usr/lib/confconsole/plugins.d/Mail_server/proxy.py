"""Webmail behind a reverse proxy"""

import subprocess

menu_label = "Reverse proxy"
menu_order = -1

COMMAND = "/usr/local/sbin/turnkey-mail-proxy"


def run():
    current = subprocess.run([COMMAND, "--status"], text=True,
                             stdout=subprocess.PIPE).stdout.split()
    value = "" if current == ["off"] else " ".join(current)
    while True:
        code, value = console.inputbox(
            "Reverse proxy",
            "If the webmail is published by a reverse proxy, enter the address "
            "of the proxy. The webmail then sees the real address of the "
            "visitors.\n\nMore addresses are separated by spaces. Leave empty "
            "for no proxy.", value, ok_label="Save")
        if code != "ok":
            return
        result = subprocess.run([COMMAND, *(value.split() or ["--off"])],
                                text=True, stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE)
        if result.returncode == 0:
            console.msgbox("Reverse proxy", "Saved.", autosize=True)
            return
        console.msgbox("Not saved", result.stderr.strip(), autosize=True)
