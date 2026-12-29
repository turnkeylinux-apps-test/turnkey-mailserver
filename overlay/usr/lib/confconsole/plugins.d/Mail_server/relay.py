"""Send through an external SMTP server"""

import subprocess

menu_label = "Outgoing mail"
menu_order = -3

COMMAND = "/usr/local/sbin/turnkey-mail-relay"
FORM = ("Use the server of a provider when port 25 is closed or the reverse "
        "name of the address cannot be set.\n\nPort: 587 or 465.")


def command(*arguments, password=None):
    """Run the command, show what it says"""
    console.infobox("Please wait...")
    result = subprocess.run(
        [COMMAND, *arguments], text=True, stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        input=None if password is None else password + "\n")
    done = result.returncode == 0
    console.msgbox("Outgoing mail", result.stdout.strip() or "Done.",
                   autosize=True)
    return done


def edit():
    values = ["", "587", ""]
    while True:
        labels = ["Server", "Port", "User"]
        code, entered = console.form(
            "External SMTP server", FORM,
            [(label, i, 0, value, i, 10, 40, 200)
             for i, (label, value) in enumerate(zip(labels, values), 1)],
            ok_label="Continue", autosize=True)
        if code != "ok":
            return
        values = [value.strip() for value in entered]
        if not all(values):
            console.msgbox("Outgoing mail", "All the values are needed.",
                           autosize=True)
            continue
        code, password = console.passwordbox(
            "Password", f"Password of {values[2]} on {values[0]}")
        if code != "ok":
            continue
        if command(f"{values[0]}:{values[1]}", values[2], password=password):
            return


def run():
    while True:
        current = subprocess.run([COMMAND, "--status"], text=True,
                                 stdout=subprocess.PIPE).stdout.strip()
        direct = current == "off"
        code, choice = console.menu(
            "Outgoing mail",
            "Now: " + ("sent directly to the destination" if direct
                       else f"sent through {current}") + "\n",
            [("Server", "Send through an external SMTP server"),
             ("Direct", "Send directly to the destination")])
        if code != "ok":
            return
        if choice == "Server":
            edit()
        elif direct:
            console.msgbox("Outgoing mail", "Already sent directly.",
                           autosize=True)
        else:
            command("--off")
