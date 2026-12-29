"""Records needed by the mail domains"""

import subprocess
import textwrap

menu_label = "DNS records"
menu_order = -4

COMMAND = "/usr/local/sbin/turnkey-mail-dns"


def show(title, *options, note=""):
    console.infobox("Please wait...")
    result = subprocess.run([COMMAND, *options], text=True,
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    lines = [part for line in (note + result.stdout).splitlines()
             for part in textwrap.wrap(line, console.width - 6) or [""]]
    console.scrollbox(title, "\n".join(lines))


def run():
    while True:
        code, choice = console.menu(
            "DNS records", "Records of the domains in PostfixAdmin\n",
            [("Show", "The records to make"),
             ("Check", "Compare with the public DNS")])
        if code != "ok":
            return
        if choice == "Show":
            show("Records to make",
                 note="To copy them, run turnkey-mail-dns through SSH.\n\n")
        else:
            show("Check", "--check")
