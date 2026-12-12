# Compila o HeadsetProbe com o compilador C# que já vem no Windows (.NET Framework 4.x). Nada para instalar.
$ErrorActionPreference = 'Stop'
$csc = Join-Path $env:WINDIR 'Microsoft.NET\Framework64\v4.0.30319\csc.exe'
if (-not (Test-Path $csc)) { $csc = Join-Path $env:WINDIR 'Microsoft.NET\Framework\v4.0.30319\csc.exe' }

& $csc /nologo /target:winexe /optimize+ /codepage:65001 `
    /out:"$PSScriptRoot\HeadsetProbe.exe" `
    /r:System.Windows.Forms.dll /r:System.Drawing.dll `
    "$PSScriptRoot\HeadsetProbe.cs"
if ($LASTEXITCODE -ne 0) { throw "Falha na compilação" }

# Autoteste do motor de gestos e do mapeamento (não toca em teclado/volume)
$p = Start-Process "$PSScriptRoot\HeadsetProbe.exe" -ArgumentList '--selftest' -Wait -PassThru
Get-Content "$PSScriptRoot\selftest_result.txt" -Encoding UTF8
if ($p.ExitCode -ne 0) { throw "Autoteste falhou" }
Write-Host "`nPronto: $PSScriptRoot\HeadsetProbe.exe"
