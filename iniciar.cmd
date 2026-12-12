@echo off
rem Abre o Headphone Bluetooth Control sem janela de console, já com prioridade sobre o player
rem (necessário para "apertar para falar"). Tire o --capturar para só observar.
start "" pythonw "%~dp0app.py" --capturar
