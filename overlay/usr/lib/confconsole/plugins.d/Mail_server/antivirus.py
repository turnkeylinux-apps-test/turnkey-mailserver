"""Refuse the messages with viruses"""

import subprocess

menu_label = "Antivirus"
menu_order = -2

COMMAND = "/usr/local/sbin/turnkey-mail-antivirus"


def run():
    enabled = subprocess.run([COMMAND, "--status"], text=True,
                             stdout=subprocess.PIPE).stdout.strip() == "on"
    if enabled:
        text = "The antivirus is on. Turn it off?"
    else:
        text = ("The antivirus is off. Turn it on?\n\nClamAV is downloaded "
                "with its signatures: it takes a few minutes, and about "
                "1.5 GB of memory more.")
    if console.yesno(text, autosize=True, title="Antivirus",
                     defaultno=True) != "ok":
        return
    console.clear_screen()
    # the output stays on the screen while it works
    done = subprocess.run([COMMAND, "--off" if enabled else "--on"])
    if done.returncode == 0:
        text = "The antivirus is " + ("off." if enabled else "on.")
    else:
        text = ("It did not work. For the details run:\n\n"
                f"{COMMAND} {'--off' if enabled else '--on'}")
    console.msgbox("Antivirus", text, autosize=True)
