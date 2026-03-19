"""Core implementation of the NetConfigWizard CLI.

This module implements the :class:`Cisco` and :class:`CiscoIOS` helper
classes plus the :func:`main` entry point used by the top-level script.
It imports validation and interactive helpers from :mod:`.utils`.
"""

from __future__ import annotations

import sys
from getpass import getpass
import logging
from typing import Any

# suppress noisy paramiko banner errors when attempting SSH to a
# telnet-only port; they appear on stderr but do not indicate a real
# failure once we fall back to telnet.
logging.getLogger("paramiko").setLevel(logging.ERROR)

import netmiko
from netmiko import (
    ConnectHandler,
    NetMikoAuthenticationException,
    NetMikoTimeoutException,
)

from . import utils


class Cisco:
    def __init__(
        self,
        ip: str,
        port: int = 22,
        device_type: str | None = None,
        username: str | None = None,
        password: str | None = None,
    ) -> None:
        self.conn_data: dict[str, Any] = {
            "ip": ip,
            "device_type": device_type,
            "username": username,
            "password": password,
            "port": port,
        }
        self._conn: netmiko.BaseConnection | None = None

    def login(self) -> netmiko.BaseConnection:
        """Establish a connection using the stored connection data.

        The first attempt is made using whatever ``device_type`` is set.
        If we encounter a timeout or other generic failure and the port is
        non-standard, assume the destination might be telnet-only and retry
        once with ``cisco_ios_telnet``.  This behaviour keeps testing against
        GNS3 sticky ports easier while still supporting genuine SSH
        sessions on other ports.
        """
        try:
            # ConnectHandler (and underlying Paramiko) may spawn a background
            # thread that prints a traceback to stderr when SSH negotiation
            # fails.  That output is noisy when we expect to try telnet
            # afterwards, so temporarily redirect stderr here.
            import io
            import contextlib

            stderr_buf = io.StringIO()
            with contextlib.redirect_stderr(stderr_buf):
                self._conn = ConnectHandler(**self.conn_data)
            return self._conn
        except NetMikoTimeoutException as e:
            # Could be an unreachable host/port *or* an SSH-vs-telnet
            # protocol mismatch (common when hitting a telnet-only lab
            # device on a non-standard port).  If the caller asked for
            # "cisco_ios" and is not on port 22, try telnet once more.
            if (
                self.conn_data.get("device_type") == "cisco_ios"
                and self.conn_data.get("port")
                and self.conn_data.get("port") != 22
            ):
                print(
                    "Warning: timeout/SSH error; retrying with telnet.",
                    file=sys.stderr,
                )
                self.conn_data["device_type"] = "cisco_ios_telnet"
                try:
                    self._conn = ConnectHandler(**self.conn_data)
                    return self._conn
                except Exception:  # pylint: disable=broad-except
                    pass
            raise RuntimeError(
                f"Unable to reach {self.conn_data['ip']}:{self.conn_data['port']}"
            ) from e
        except NetMikoAuthenticationException as e:
            raise RuntimeError("Authentication failed") from e
        except Exception as e:  # pylint: disable=broad-except
            # Generic failure - also attempt the telnet retry path if appropriate.
            if (
                self.conn_data.get("device_type") == "cisco_ios"
                and self.conn_data.get("port")
                and self.conn_data.get("port") != 22
            ):
                print(
                    "Warning: connection attempt failed; retrying with telnet.",
                    file=sys.stderr,
                )
                self.conn_data["device_type"] = "cisco_ios_telnet"
                try:
                    self._conn = ConnectHandler(**self.conn_data)
                    return self._conn
                except Exception:  # pylint: disable=broad-except
                    pass
            raise

    def disconnect(self) -> None:
        if self._conn:
            try:
                self._conn.disconnect()
            except Exception:  # pylint: disable=broad-except
                pass
            finally:
                self._conn = None


class CiscoIOS(Cisco):
    def __init__(self, prompt: bool = False, **kwargs) -> None:
        self._conn: netmiko.BaseConnection | None = None
        self.role: str | None = None  # will be "switch" or "router"
        if prompt:
            # gather connection details with basic validation
            while True:
                ip = input("Enter target device IP address: ").strip()
                if utils._valid_ip(ip):
                    break
                print("Invalid IP address; try again.")
            while True:
                port_raw = input("Enter port address [22]: ").strip()
                if not port_raw:
                    port = 22
                    break
                try:
                    port = int(port_raw)
                    if 1 <= port <= 65535:
                        break
                except ValueError:
                    pass
                print("Port must be an integer between 1 and 65535.")
            while True:
                username = input("Enter username: ").strip()
                if username:
                    break
                print("Username cannot be empty.")
            password = getpass("Enter password: ")
            kwargs.update(ip=ip, port=port, username=username, password=password)

        # default to SSH; caller may override
        kwargs.setdefault("device_type", "cisco_ios")
        super().__init__(**kwargs)

    def set_hostname(self) -> None:
        """Prompt for a new hostname and apply it."""
        if not self._conn:
            raise RuntimeError("not connected")
        print("\n-- set hostname --")
        while True:
            name = input("Enter desired hostname: ").strip()
            if not name:
                print("[skip] no hostname supplied")
                return
            if not utils._valid_hostname(name):
                print(
                    "Hostname may only contain letters, digits or hyphens and must not start or end with a hyphen; try again."
                )
                continue
            break
        cmds = [f"hostname {name}"]
        try:
            resp = self._conn.send_config_set(cmds, cmd_verify=False)
            print(resp)
            print(f"hostname set to {name}\n")
        except Exception as exc:
            print(f"failed to set hostname: {exc}", file=sys.stderr)

    def enable_ssh(self) -> None:
        """Configure SSH version 2 with user interaction.

        Prompts for domain name, RSA key size, and optionally creates a local
        user for SSH login.  The generated commands are applied in one go.
        """
        print("\n-- SSH configuration --")
        if not self._conn:
            raise RuntimeError("not connected")

        cmds: list[str] = []
        while True:
            domain = input("Enter ip domain-name (blank to skip): ").strip()
            if not domain:
                break
            if utils._valid_domain(domain):
                cmds.append(f"ip domain-name {domain}")
                break
            print("Invalid domain name; try again or leave blank to skip.")
        while True:
            size_raw = input("RSA key modulus size [1024]: ").strip()
            if not size_raw:
                size = 1024
                break
            if size_raw.isdigit() and int(size_raw) >= 512:
                size = int(size_raw)
                break
            print(
                "Invalid key size (must be an integer ≥ 512); try again or press Enter to skip."
            )
        cmds.append(f"crypto key generate rsa modulus {size}")
        cmds.append("ip ssh version 2")

        # only add local user config if role is router or switch; both ok
        if utils._ask_yes_no("Create local user for SSH? (y/n): ", default=False):
            usr = input(" username: ").strip()
            pwd = getpass(" password: ")
            if usr and pwd:
                cmds.append(f"username {usr} privilege 15 secret {pwd}")
                # ensure vty uses local database
                cmds.append("line vty 0 4")
                cmds.append("transport input ssh")
                cmds.append("login local")

        try:
            resp = self._conn.send_config_set(cmds, cmd_verify=False)
            print(resp)
            if "% Invalid" in resp or "% Incomplete" in resp:
                print(
                    "some SSH commands were rejected by the device; check support",
                    file=sys.stderr,
                )
        except Exception as exc:
            print(f"failed to enable ssh: {exc}", file=sys.stderr)

    def configure_interfaces(self) -> None:
        """Dispatch to router or switch interface configuration."""
        if self.role == "switch":
            return self._configure_switch_interfaces()
        else:
            return self._configure_router_interfaces()

    def _configure_router_interfaces(self) -> None:
        # reuse previous logic
        if not self._conn:
            raise RuntimeError("not connected")
        output = self._conn.send_command("show ip interface brief", use_textfsm=True)
        interfaces: list[str] = []
        if isinstance(output, list):
            for row in output:
                iface = row.get("interface")
                if iface:
                    interfaces.append(iface)
        else:
            for line in output.splitlines():
                if line.lower().startswith("interface"):
                    continue
                parts = line.split()
                if parts:
                    interfaces.append(parts[0])
        if not interfaces:
            print("No interfaces found.")
            return
        while True:
            print("\nAvailable interfaces:")
            for idx, iface in enumerate(interfaces, start=1):
                print(f"{idx}. {iface}")
            choice = input("Select interface number to configure (blank to finish): ").strip()
            if not choice:
                break
            if not choice.isdigit() or int(choice) < 1 or int(choice) > len(interfaces):
                print("Invalid selection.")
                continue
            iface = interfaces[int(choice) - 1]
            print(f"\nConfiguring {iface}")
            # collect IP and mask with validation loops
            while True:
                ip = input("  IP address (blank to skip): ").strip()
                if not ip:
                    break
                if utils._valid_ip(ip):
                    break
                print("  Invalid IP address; try again or leave blank to skip.")
            mask = None
            if ip:
                while True:
                    mask = input("  Subnet mask: ").strip()
                    if not mask or utils._valid_mask(mask):
                        break
                    print("  Invalid mask; try again or leave blank to skip.")
            up = utils._ask_yes_no("  admin up? (y/n, default yes): ", default=True)
            cmds: list[str] = [f"interface {iface}"]
            if ip:
                if mask:
                    cmds.append(f"ip address {ip} {mask}")
                else:
                    print("  mask required when specifying IP, skipping IP")
            if not up:
                cmds.append("shutdown")
            else:
                cmds.append("no shutdown")
            try:
                resp = self._conn.send_config_set(cmds, cmd_verify=False)
                print(resp)
            except Exception as exc:
                print(f"error configuring {iface}: {exc}", file=sys.stderr)

    def _configure_switch_interfaces(self) -> None:
        if not self._conn:
            raise RuntimeError("not connected")
        output = self._conn.send_command("show ip interface brief", use_textfsm=True)
        interfaces: list[str] = []
        if isinstance(output, list):
            for row in output:
                iface = row.get("interface")
                if iface:
                    interfaces.append(iface)
        else:
            for line in output.splitlines():
                if line.lower().startswith("interface"):
                    continue
                parts = line.split()
                if parts:
                    interfaces.append(parts[0])
        if not interfaces:
            print("No interfaces found.")
            return
        while True:
            print("\nAvailable interfaces:")
            for idx, iface in enumerate(interfaces, start=1):
                print(f"{idx}. {iface}")
            choice = input("Select interface number to configure (blank to finish): ").strip()
            if not choice:
                break
            if not choice.isdigit() or int(choice) < 1 or int(choice) > len(interfaces):
                print("Invalid selection.")
                continue
            iface = interfaces[int(choice) - 1]
            print(f"\nConfiguring {iface}")
            # choose switchport mode
            while True:
                mode = input("  switchport mode (access/trunk, blank skip): ").strip().lower()
                if not mode or mode in ("access", "trunk"):
                    break
                print("  please enter access, trunk, or leave blank to skip")
            cmds: list[str] = [f"interface {iface}"]
            if mode == "access":
                # ensure a valid access VLAN or blank
                while True:
                    vlan = input("  access VLAN: ").strip()
                    if not vlan:
                        break
                    if utils._valid_vlan(vlan):
                        cmds.append(f"switchport mode access")
                        cmds.append(f"switchport access vlan {vlan}")
                        break
                    print("  invalid VLAN; enter a number 1-4094 or leave blank to skip")
            elif mode == "trunk":
                # ask until at least one valid VLAN or blank
                while True:
                    allowed = input("  allowed VLANs (comma sep): ").strip()
                    cmds.append("switchport mode trunk")
                    if not allowed:
                        break
                    # validate each
                    good = []
                    for tok in allowed.split(","):
                        tok = tok.strip()
                        if utils._valid_vlan(tok):
                            good.append(tok)
                        else:
                            print(f"  dropping invalid VLAN {tok}", file=sys.stderr)
                    if good:
                        cmds.append(f"switchport trunk allowed vlan {','.join(good)}")
                        break
                    print("  no valid VLANs entered; try again or leave blank to skip")
            up = utils._ask_yes_no("  admin up? (y/n, default yes): ", default=True)
            if not up:
                cmds.append("shutdown")
            else:
                cmds.append("no shutdown")
            try:
                resp = self._conn.send_config_set(cmds, cmd_verify=False)
                print(resp)
            except Exception as exc:
                print(f"error configuring {iface}: {exc}", file=sys.stderr)

    def create_users(self) -> None:
        """Interactively add local users to the device.

        Asks for username, privilege level (default 15) and secret password for
        each entry.  Stops when an empty username is entered.  Each user is
        configured separately so that a failure on one does not prevent others
        from being created, and any errors from Netmiko are caught and printed
        without aborting the whole operation.
        """
        print("\n-- user creation --")
        if not self._conn:
            raise RuntimeError("not connected")

        while True:
            usr = input("username (blank to stop): ").strip()
            if not usr:
                break
            while True:
                priv_raw = input(" privilege level [15]: ").strip()
                if not priv_raw:
                    privilege = 15
                    break
                if utils._valid_priv(priv_raw):
                    privilege = int(priv_raw)
                    break
                print("Invalid privilege value (0–15); try again.")
            while True:
                pwd = getpass("secret password: ")
                if pwd:
                    break
                print("Password required.")

            cmd = f"username {usr} privilege {privilege} secret {pwd}"
            try:
                # disable post-command prompt verification to avoid pattern errors
                resp = self._conn.send_config_set([cmd], cmd_verify=False)
                print(resp)
                if "% Invalid" in resp or "% Incomplete" in resp:
                    print(
                        f"warning: device rejected command for user {usr}",
                        file=sys.stderr,
                    )
            except Exception as exc:
                # record brief error and continue
                print(f"failed to create user {usr}: {exc}", file=sys.stderr)
                continue

    def configure_vlans(self) -> None:
        """Create/configure one or more VLANs on the device.

        Prompts the user for a comma-separated list of VLAN IDs and optionally
        names each VLAN with a default name.  The connection must already be
        established (login called).
        """
        if not self._conn:
            raise RuntimeError("not connected")

        while True:
            raw = input("Enter VLAN ID(s) (comma separated): ")
            vlan_ids = []
            for token in raw.split(","):
                token = token.strip()
                if not token:
                    continue
                if not utils._valid_vlan(token):
                    print(f"skipping invalid VLAN '{token}' (must be 1-4094)", file=sys.stderr)
                    continue
                vlan_ids.append(token)

            if vlan_ids:
                break
            print("No valid VLANs supplied; please try again or leave blank to cancel.")
            if not raw.strip():
                return

        cmds: list[str] = []
        for vid in vlan_ids:
            cmds.append(f"vlan {vid}")
            cmds.append(f"name VLAN_{vid}")

        print(f"sending configuration for VLANs: {', '.join(vlan_ids)}")
        try:
            resp = self._conn.send_config_set(cmds, cmd_verify=False)
            print(resp)
            # look for Cisco IOS error indicators
            if "% Invalid" in resp or "% Incomplete" in resp:
                print(
                    "Note: some VLAN commands were rejected by the device;"
                    " it may not support VLAN configuration.",
                    file=sys.stderr,
                )
        except Exception as exc:
            print(f"failed to configure VLANs: {exc}", file=sys.stderr)

    def populate_interface_list(self) -> None:
        """Shutdown interfaces whose status/proto is down.

        This method will reuse an existing connection if one is already open;
        otherwise it calls :meth:`login` to establish one.  The connection is
        _not_ automatically closed so that it can be reused by other menu
        actions; closing is the caller's responsibility.
        """
        # obtain a live connection
        conn = self._conn or self.login()

        raw = conn.send_command("show ip interface brief", use_textfsm=True)
        # show raw output for user's awareness
        print("\n--- raw 'show ip interface brief' output ---")
        if isinstance(raw, list):
            # textfsm output prints poorly, so convert back to text for display
            import pprint

            pprint.pprint(raw)
        else:
            print(raw)
        print("--- end raw output ---\n")

        # produce a list of dicts with the relevant columns so that the
        # remainder of the logic is identical for both textfsm and manual
        # parsing.
        rows: list[dict] = []
        if isinstance(raw, list):
            rows = raw
        else:
            # use a regex to parse each line; status can contain spaces
            import re

            pattern = re.compile(r"^(?P<intf>\S+)\s+\S+\s+\S+\s+\S+\s+(?P<status>.+?)\s+(?P<proto>\S+)$")
            for line in raw.splitlines():
                if line.lower().startswith("interface"):
                    continue
                m = pattern.match(line)
                if not m:
                    continue
                rows.append({
                    "interface": m.group("intf"),
                    "status": m.group("status"),
                    "proto": m.group("proto"),
                })

        down_ifaces: list[str] = []
        for row in rows:
            status = row.get("status", "").lower()
            proto = row.get("proto", "").lower()
            if "administratively down" in status:
                continue
            if status == "down" or proto == "down":
                iface = row.get("interface", "")
                if not iface or iface.lower().startswith("loopback"):
                    continue
                down_ifaces.append(iface)

        if not down_ifaces:
            print("[info] no interfaces eligible for shutdown")
            return

        print(f"[action] will shutdown: {', '.join(down_ifaces)}")
        for iface in down_ifaces:
            cmds = [f"interface {iface}", "shutdown"]
            try:
                resp = conn.send_config_set(cmds, cmd_verify=False)
                print(f"{iface} -> {resp.splitlines()[-1]}")
            except Exception as exc:
                print(f"failed to shut {iface}: {exc}", file=sys.stderr)

        # optional verify
        print(conn.send_command("show ip interface brief"))


def main() -> None:
    # introduction banner
    print("\n" + "=" * 50)
    print("##   NetConfigWizard - Interactive Cisco Configuration   ##")
    print("""A menu-driven tool for routers and switches.
Supports hostname, users, SSH, VLANs, interfaces, and port shutdowns.
Designed for lab environments and educational use.
""".strip())
    print("=" * 50 + "\n")

    try:
        csr = CiscoIOS(prompt=True)
    except KeyboardInterrupt:
        print("\n[input cancelled] exiting.")
        sys.exit(1)

    try:
        csr.login()
    except RuntimeError as err:
        print(f"error: {err}", file=sys.stderr)
        sys.exit(1)

    # choose device role
    while True:
        print("\nChoose device type (or Q to quit):")
        print("1. Switch")
        print("2. Router")
        print("Q. Quit")
        dev_choice = input("Selection: ").strip().lower()
        if dev_choice == "1":
            csr.role = "switch"
            break
        elif dev_choice == "2":
            csr.role = "router"
            break
        elif dev_choice in ("q", "quit"):
            print("Exiting.")
            return
        else:
            print("Invalid choice.")

    # menu loop
    while True:
        print("\n====================================")
        print(f"{csr.role.capitalize()} configuration menu")
        print("1. Set hostname")
        print("2. Create users")
        print("3. Enable SSH version 2")
        if csr.role == "switch":
            print("4. Define VLANs")
            print("5. Configure interfaces")
            print("6. Disable unused interfaces")
            print("7. Quit")
        else:
            print("4. Configure interfaces")
            print("5. Disable unused interfaces")
            print("6. Quit")
        choice = input("Select an option: ").strip()
        if choice == "1":
            csr.set_hostname()
        elif choice == "2":
            csr.create_users()
        elif choice == "3":
            csr.enable_ssh()
        elif choice == "4":
            if csr.role == "switch":
                csr.configure_vlans()
            else:
                csr.configure_interfaces()
        elif choice == "5":
            if csr.role == "switch":
                csr.configure_interfaces()
            else:
                csr.populate_interface_list()
        elif choice == "6":
            if csr.role == "switch":
                csr.populate_interface_list()
            else:
                break
        elif choice == "7" and csr.role == "switch":
            break
        elif choice.lower() in ("q", "quit"):
            break
        else:
            print("Invalid choice.")

    csr.disconnect()


if __name__ == "__main__":
    main()
