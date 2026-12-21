# The BOOTSEL button: pressed while a file called "button" exists.
import os


def bootsel_button():
    try:
        os.stat("button")
        return 1
    except OSError:
        return 0
