"""Usage:
  python3 -m agentpilot setup [--lang en|pl] [--answers FILE.json] [--firmware-dir DIR]
                                         wizard; writes ~/.config/agent-pilot/*.json (chmod 600)
  python3 -m agentpilot start            run the server
  python3 -m agentpilot ask "text"       send a typed command to the agent (test without the device)
  python3 -m agentpilot device [--port /dev/cu.usbmodem...] [--print]
                                         put Wi-Fi + server (or VPS https URL) + token on the device over USB (needs pyserial),
                                         or print the line for the browser installer
  python3 -m agentpilot hook-install     add the Claude Code hook (Notification + Stop)
  python3 -m agentpilot hook-remove      remove it again
  python3 -m agentpilot token            print the token
"""
import getpass
import json
import os
import sys

from . import config as cfg


def _opt(argv, name, default=None):
    if name in argv:
        i = argv.index(name)
        if i + 1 < len(argv):
            return argv[i + 1]
    return default


def device_line(device):
    return "CFG " + json.dumps(device, separators=(",", ":"))


def push_serial(port, line):
    try:
        import serial  # pyserial
        from serial.tools import list_ports
    except ImportError:
        print("pip install pyserial   (or use the browser installer: web-installer/index.html)", file=sys.stderr)
        return 2
    if not port:
        ports = [p.device for p in list_ports.comports() if "usbmodem" in p.device or "ttyACM" in p.device]
        if len(ports) != 1:
            print(f"Pass --port (found: {', '.join(ports) or 'none'})", file=sys.stderr)
            return 2
        port = ports[0]
    import time
    with serial.Serial(port, 115200, timeout=3) as s:
        time.sleep(1.5)  # opening the USB port can restart the device; let it boot
        s.reset_input_buffer()
        s.write((line + "\n").encode())
        s.flush()
        for _ in range(20):
            got = s.readline().decode("utf-8", "replace").strip()
            if got.startswith("CFG OK"):
                print("Device configured; it restarts now.")
                return 0
            if got.startswith("CFG ERR"):
                print(got, file=sys.stderr)
                return 1
    print("No answer from the device (is the Agent Pilot firmware on it?).", file=sys.stderr)
    return 1


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv or argv[0] in ("-h", "--help", "help"):
        print(__doc__)
        return 0
    cmd = argv[0]
    if cmd == "setup":
        from . import wizard
        answers_file = _opt(argv, "--answers")
        if answers_file:
            with open(answers_file, encoding="utf-8") as f:
                answers = json.load(f)
        else:
            answers = wizard.ask_all(wizard.Interactive(secret=getpass.getpass), _opt(argv, "--lang"))
        fw = _opt(argv, "--firmware-dir") or os.path.join(os.path.dirname(os.path.dirname(
            os.path.dirname(os.path.abspath(__file__)))), "firmware")
        written = wizard.write_all(answers, _opt(argv, "--config-dir"), fw)
        t = wizard.T[answers.get("language", "en") if answers.get("language") in ("en", "pl") else "en"]
        print(t["done"])
        for p in written:
            print("  " + p)
        print(t["next"])
        return 0
    if cmd in ("hook-install", "hook-remove"):
        from . import hook
        settings = _opt(argv, "--settings") or os.path.expanduser("~/.claude/settings.json")
        if cmd == "hook-install":
            print("Added:", ", ".join(hook.install(settings, hook.hook_command())) or "already there")
        else:
            print("Removed:", ", ".join(hook.uninstall(settings)) or "nothing")
        return 0
    try:
        conf = cfg.load(_opt(argv, "--config"))
    except cfg.ConfigError as e:
        print(f"Error: {e}", file=sys.stderr)
        return 2
    if cmd == "token":
        print(conf["token"])
        return 0
    if cmd == "device":
        path = os.path.join(os.path.dirname(conf["_path"]), "device.json")
        with open(path, encoding="utf-8") as f:
            line = device_line(json.load(f))
        if "--print" in argv:
            print(line)
            return 0
        return push_serial(_opt(argv, "--port"), line)
    if cmd == "ask":
        from . import agents
        print(agents.make(conf).ask(agents.build_prompt(argv[1], 0, "typed", conf["language"])))
        return 0
    if cmd == "start":
        from .server import App, run
        run(App(conf))
        return 0
    print(f"Unknown command: {cmd}\n{__doc__}", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
