# NetConfigWizard

**NetConfigWizard** is an interactive, menu‑driven Python utility designed
for configuring Cisco routers and switches in lab and production
environments.  It supports a wide range of common tasks while
emphasising safety and reproducibility, making it ideal for network
engineers, students and automation hobbyists.

---

## 🚀 Features

- **Device‑agnostic connection** via SSH or Telnet (automatic fallback).
- **Role detection**: choose between *router* and *switch* workflows.
- **Hostname management** with validation to avoid prompt mismatches.
- **User account creation** (with privilege level and secret password).
- **SSH configuration** including domain name, RSA key generation and
  optional local user for login.
- **Interface configuration** for routers and switches (IP, mask, state,
  VLAN settings, trunks, etc.).
- **VLAN definition** on switches (bulk creation with optional names).
- **Automated shutdown** of unused interfaces based on `show ip
  interface brief` output.
- **Comprehensive input validation** for IPs, masks, VLAN IDs, privilege
  levels, hostnames, etc.
- **Clean, modular codebase** ready for extension or reuse as a library.
- **Stderr warnings and error handling** so operations continue even if
  a command fails.

## 🔐 Security & Best Practices

- Passwords are read with `getpass()` to avoid echoing on the terminal.
- SSH fingerprint verification is left to `netmiko`; no credentials are
  stored in the script.
- Input validation prevents injection of unexpected characters (e.g. no
  parentheses in hostnames that would break prompt regex matching).
- Commands are sent with `cmd_verify=False` to bypass troublesome
  prompt‑matching behaviour after prompt changes.
- User interaction is minimized for unattended runs (the `prompt` flag is
  optional and can be replaced by passing parameters programmatically).

> ⚠️ **Backup your configuration before running this tool!**
> Always save your device configuration (`write memory` / `copy running-config
> startup-config`) before applying bulk changes.  Although the script uses
> caution, mis‑typed commands or logic bugs could still modify or erase
> settings.

## 📦 Repository Structure

```
NetConfigWizard/           # top‑level project folder
├── README.md              # this document
├── NetConfigWizard.py     # lightweight entry point script
└── netconfigwizard/       # Python package
    ├── __init__.py        # package metadata
    ├── core.py            # main classes and CLI implementation
    └── utils.py           # validation helpers and interactive routines
```

This layout allows the code to be imported as a library (`import
netconfigwizard`) while still providing a standalone script for simple
execution.

## 🛠 Installation

### Lab Environment

1. **Clone the repository** to your lab workstation:

   ```bash
   git clone https://github.com/rashidsharafat/NetConfigWizard.git
   cd NetConfigWizard
   ```

2. **Create a virtual environment** (recommended):

   ```bash
   python -m venv .venv
   source .venv/bin/activate   # or .\venv\Scripts\Activate.ps1 on Windows
   ```

3. **Install dependencies**:

   ```bash
   pip install netmiko
   ```

   You may install additional packages in the virtualenv as needed.

4. **Run the script**:

   ```bash
   python NetConfigWizard.py
   ```

   or

   ```bash
   python -m netconfigwizard
   ```

### Production Environment

1. Follow the same cloning and virtual environment steps as above.
2. Consider installing the package with `pip install -e .` and creating
   a dedicated non‑privileged account to run the utility.
3. Use configuration management (Ansible, Salt, etc.) to deploy the
   script to network automation servers.
4. Schedule regular backups of device configurations; do **not** run the
   wizard against live devices without a recent backup.

## 📄 Usage

After launching, the utility will prompt for device connection details.
Once connected you will be asked to specify whether the target is a
switch or router and then presented with a menu of actions.  Most
prompts include sensible defaults and loop until valid input is
received.

The code can also be imported and called programmatically:

```python
from netconfigwizard.core import CiscoIOS

csr = CiscoIOS(ip='10.0.0.1', username='admin', password='secret')
csr.login()
csr.role = 'router'
csr.set_hostname()
# ...
csr.disconnect()
```

This is useful for integrating the logic into larger automation flows.

## ⚠️ Disclaimer

* **BACK UP DEVICE CONFIGURATIONS** before running.
* This tool is provided *as‑is* for educational and lab use.  While every
care has been taken to validate inputs and handle errors gracefully, no
warranty is implied.
* Always test changes in a controlled environment (GNS3, VIRL, etc.)
before deploying to production.
* Use SSH where possible; do not expose plain‑text credentials on
untrusted networks.

By using this script you acknowledge that you are responsible for any
changes made to your equipment.

---

Feel free to fork, improve, or extend the code.  Pull requests are
welcome!  Happy networking. 😊