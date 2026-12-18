"""示波器连接检查（Tektronix MDO34，pyvisa-py，LAN 直连）。

用法（在 Part-3 目录下）：
    .venv\\Scripts\\python.exe -I scripts\\osc_check.py            # 用默认地址
    .venv\\Scripts\\python.exe -I scripts\\osc_check.py --discover # 先搜索 LAN 上的仪器
    .venv\\Scripts\\python.exe -I scripts\\osc_check.py 169.254.8.199
"""
import sys

import pyvisa

DEFAULT_IP = "169.254.33.100"  # 12/02 之后：示波器回到了面板设置的地址（之前一度是 169.254.8.199）


def main():
    rm = pyvisa.ResourceManager("@py")
    args = sys.argv[1:]
    if "--discover" in args:
        found = sorted(set(rm.list_resources("?*")))
        print("Found:", found or "(none)")
        args = [a for a in args if a != "--discover"]
        if not args and found:
            resource = found[0]
        else:
            resource = f"TCPIP::{args[0] if args else DEFAULT_IP}::INSTR"
    else:
        resource = f"TCPIP::{args[0] if args else DEFAULT_IP}::INSTR"

    print("Connect:", resource)
    scope = rm.open_resource(resource)
    scope.timeout = 5000
    print("IDN:", scope.query("*IDN?").strip())
    scope.close()


if __name__ == "__main__":
    main()
