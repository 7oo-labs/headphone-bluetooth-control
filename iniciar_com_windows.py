"""Liga ou desliga a abertura automática do app quando você entra no Windows.

    python iniciar_com_windows.py            liga (cria um atalho na pasta Inicializar)
    python iniciar_com_windows.py desligar   desliga (apaga esse atalho)
    python iniciar_com_windows.py status     diz se está ligado
    python iniciar_com_windows.py area-de-trabalho   cria um atalho do app na área de trabalho

O atalho abre o app minimizado e já com prioridade sobre o player (--capturar --minimizado).
Rode num terminal normal do Windows (não de dentro de outro app), para o atalho ir para a sua pasta de verdade.
"""
from __future__ import annotations

import os
import subprocess
import sys

PASTA = os.path.dirname(os.path.abspath(__file__))
INICIALIZAR = os.path.join(os.environ["APPDATA"], r"Microsoft\Windows\Start Menu\Programs\Startup")
ATALHO = os.path.join(INICIALIZAR, "Headphone Bluetooth Control.lnk")


def pythonw() -> str:
    p = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
    return p if os.path.isfile(p) else sys.executable


def _criar_atalho(caminho: str, args: str) -> None:
    ps = (
        "if ($env:ATALHO -eq 'DESKTOP') { $env:ATALHO = Join-Path ([Environment]::GetFolderPath('Desktop')) "
        "'Headphone Bluetooth Control.lnk' };"
        "$s = (New-Object -ComObject WScript.Shell).CreateShortcut($env:ATALHO);"
        "$s.TargetPath = $env:ALVO; $s.Arguments = $env:ARGS; $s.WorkingDirectory = $env:PASTA;"
        "$s.Description = 'Botões do fone: apertar para falar e ouvir respostas'; $s.Save(); $env:ATALHO"
    )
    env = dict(os.environ, ATALHO=caminho, ALVO=pythonw(), PASTA=PASTA,
               ARGS=f'"{os.path.join(PASTA, "app.py")}" {args}')
    r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", ps], env=env, check=True,
                       capture_output=True, text=True)
    return r.stdout.strip()


def ligar() -> None:
    os.makedirs(INICIALIZAR, exist_ok=True)
    _criar_atalho(ATALHO, "--capturar --minimizado")
    print("Ligado: o app vai abrir sozinho, minimizado, quando você entrar no Windows.")


def atalho_na_area_de_trabalho() -> None:
    print("Atalho criado:", _criar_atalho("DESKTOP", "--capturar"))


def desligar() -> None:
    if os.path.exists(ATALHO):
        os.remove(ATALHO)
    print("Desligado: o app não abre mais sozinho.")


def main() -> int:
    cmd = (sys.argv[1:] or ["ligar"])[0]
    if cmd == "desligar":
        desligar()
    elif cmd == "area-de-trabalho":
        atalho_na_area_de_trabalho()
    elif cmd == "status":
        print("Ligado." if os.path.exists(ATALHO) else "Desligado.")
    else:
        ligar()
    return 0


if __name__ == "__main__":
    sys.exit(main())
