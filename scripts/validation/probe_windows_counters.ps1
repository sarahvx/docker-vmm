#requires -Version 5.1
[CmdletBinding(DefaultParameterSetName = 'Inventario')]
param(
    [Parameter(Mandatory)]
    [string]$Saida,

    [Parameter(Mandatory, ParameterSetName = 'Coleta')]
    [ValidateNotNullOrEmpty()]
    [string[]]$Caminho,

    [Parameter(ParameterSetName = 'Coleta')]
    [ValidateRange(1, 300)]
    [int]$Amostras = 12
)

$ErrorActionPreference = 'Stop'
if ($env:OS -ne 'Windows_NT') { throw 'Execute no PowerShell do host Windows.' }
foreach ($item in $Caminho) {
    if ($item -notmatch '^\\[^\\*]+\\[^\\*]+$') {
        throw "Use um caminho local sem curinga, copiado do inventario: $item"
    }
}

function Write-Registro($Registro) {
    $gravador.WriteLine((ConvertTo-Json -InputObject $Registro -Depth 4 -Compress))
}

function Write-Inventario {
    Get-Counter -ListSet '*' -ErrorAction Continue 2>&1 | ForEach-Object {
        if ($_ -is [System.Management.Automation.ErrorRecord]) {
            $status = 'erro_inventario'
            if ($_.CategoryInfo.Category -eq 'PermissionDenied' -or
                $_.Exception -is [UnauthorizedAccessException] -or
                $_.FullyQualifiedErrorId -like 'CounterSetEnumAccessDenied*') {
                $status = 'acesso_negado'
            }
            Write-Registro @{
                tipo = 'erro_inventario'; status = $status
                erro_id = $_.FullyQualifiedErrorId; mensagem = $_.ToString()
            }
        } else {
            Write-Registro @{
                tipo = 'conjunto'; conjunto = $_.CounterSetName
                tipo_conjunto = $_.CounterSetType.ToString(); descricao = $_.Description
                caminhos = @($_.Paths); caminhos_com_instancias = @($_.PathsWithInstances)
            }
        }
    }
}

function Get-StatusPdh([uint32]$Codigo) {
    switch ('{0:X8}' -f $Codigo) {
        '800007D1' { 'ausente' }       # PDH_CSTATUS_NO_INSTANCE
        'C0000BB8' { 'ausente' }       # PDH_CSTATUS_NO_OBJECT
        'C0000BB9' { 'ausente' }       # PDH_CSTATUS_NO_COUNTER
        'C0000BDB' { 'acesso_negado' } # PDH_ACCESS_DENIED
        '00000005' { 'acesso_negado' } # ERROR_ACCESS_DENIED
        '80070005' { 'acesso_negado' } # E_ACCESSDENIED
        default    { 'leitura_invalida' }
    }
}

function Write-Coleta {
    # PDH mantem a consulta entre leituras e devolve codigos mesmo em sistemas localizados.
    if (-not ('DockerVmmPdh' -as [type])) {
        Add-Type -TypeDefinition @'
using System;
using System.Runtime.InteropServices;

public static class DockerVmmPdh {
    [StructLayout(LayoutKind.Sequential)]
    public struct Valor {
        public uint Status;
        public double Numero;
    }

    public const uint FormatoDoubleSemTeto = 0x00000200 | 0x00008000;

    [DllImport("pdh.dll", ExactSpelling = true)]
    public static extern uint PdhOpenQueryW(IntPtr fonte, UIntPtr dados, out IntPtr consulta);
    [DllImport("pdh.dll", ExactSpelling = true, CharSet = CharSet.Unicode)]
    public static extern uint PdhValidatePathW(string caminho);
    [DllImport("pdh.dll", ExactSpelling = true, CharSet = CharSet.Unicode)]
    public static extern uint PdhAddCounterW(IntPtr consulta, string caminho, UIntPtr dados, out IntPtr contador);
    [DllImport("pdh.dll", ExactSpelling = true)]
    public static extern uint PdhCollectQueryDataWithTime(IntPtr consulta, out long filetime);
    [DllImport("pdh.dll", ExactSpelling = true)]
    public static extern uint PdhGetFormattedCounterValue(IntPtr contador, uint formato, IntPtr tipo, ref Valor valor);
    [DllImport("pdh.dll", ExactSpelling = true)]
    public static extern uint PdhCloseQuery(IntPtr consulta);
}
'@
    }

    $consulta = [IntPtr]::Zero
    try {
        $abertura = [DockerVmmPdh]::PdhOpenQueryW([IntPtr]::Zero, [UIntPtr]::Zero, [ref]$consulta)
        $contadores = @(foreach ($item in ($Caminho | Sort-Object -Unique)) {
            $handle = [IntPtr]::Zero
            $codigo = $abertura
            $etapa = 'abrir_consulta'
            if ($codigo -eq 0) {
                $etapa = 'validar_caminho'
                $codigo = [DockerVmmPdh]::PdhValidatePathW($item)
            }
            if ($codigo -eq 0) {
                $etapa = 'adicionar_contador'
                $codigo = [DockerVmmPdh]::PdhAddCounterW($consulta, $item, [UIntPtr]::Zero, [ref]$handle)
            }
            [pscustomobject]@{ Caminho = $item; Handle = $handle; Codigo = $codigo; Etapa = $etapa }
        })
        $ativos = @($contadores | Where-Object { $_.Codigo -eq 0 }).Count
        $frequencia = [Diagnostics.Stopwatch]::Frequency
        $alvo = [Diagnostics.Stopwatch]::GetTimestamp()
        $anterior = $null
        $preparar = $true

        # A tentativa 0 prepara os valores de referencia para os contadores de taxa.
        for ($i = 0; $i -le $Amostras; $i++) {
            $restanteMs = ($alvo - [Diagnostics.Stopwatch]::GetTimestamp()) * 1000.0 / $frequencia
            if ($restanteMs -gt 0) { Start-Sleep -Milliseconds ([int][Math]::Ceiling($restanteMs)) }

            $inicio = [Diagnostics.Stopwatch]::GetTimestamp()
            $codigoConsulta = $null
            $filetime = [long]0
            if ($ativos -gt 0) {
                $codigoConsulta = [DockerVmmPdh]::PdhCollectQueryDataWithTime($consulta, [ref]$filetime)
            }
            $instante = [Diagnostics.Stopwatch]::GetTimestamp()
            $epochMs = [DateTimeOffset]::UtcNow.ToUnixTimeMilliseconds()
            $intervalo = if ($null -ne $anterior) { ($instante - $anterior) / [double]$frequencia }

            foreach ($contador in $contadores) {
                $registro = @{
                    tipo = 'leitura'; tentativa = $i; caminho = $contador.Caminho
                    epoch_ms = $epochMs; monotonic_ticks = $instante; intervalo_s = $intervalo
                    duracao_consulta_s = ($instante - $inicio) / [double]$frequencia
                    filetime_pdh = $null; codigo_consulta = $null
                    etapa = $contador.Etapa; codigo_pdh = ('0x{0:X8}' -f $contador.Codigo)
                    cstatus_pdh = $null; status = 'preparacao'; valor = $null
                }
                if ($null -ne $codigoConsulta) { $registro.codigo_consulta = '0x{0:X8}' -f $codigoConsulta }
                if ($filetime -gt 0 -and $codigoConsulta -eq 0) { $registro.filetime_pdh = $filetime.ToString() }

                if ($contador.Codigo -ne 0) {
                    $registro.status = Get-StatusPdh $contador.Codigo
                } elseif ($codigoConsulta -ne 0) {
                    $registro.etapa = 'coletar_consulta'
                    $registro.codigo_pdh = $registro.codigo_consulta
                    $registro.status = Get-StatusPdh $codigoConsulta
                    # Uma consulta sem dados pode ter perdido uma instancia. Revalide o caminho.
                    if ($registro.status -eq 'leitura_invalida') {
                        $codigo = [DockerVmmPdh]::PdhValidatePathW($contador.Caminho)
                        if ($codigo -ne 0) {
                            $registro.etapa = 'revalidar_caminho'
                            $registro.codigo_pdh = '0x{0:X8}' -f $codigo
                            $registro.status = Get-StatusPdh $codigo
                        }
                    }
                } elseif ($preparar) {
                    $registro.etapa = 'coletar_consulta'
                } else {
                    $registro.etapa = 'formatar_valor'
                    $valor = New-Object 'DockerVmmPdh+Valor'
                    $valor.Status = [uint32]::MaxValue  # Detecta se a API escreveu CStatus.
                    $codigo = [DockerVmmPdh]::PdhGetFormattedCounterValue(
                        $contador.Handle, [DockerVmmPdh]::FormatoDoubleSemTeto, [IntPtr]::Zero, [ref]$valor)
                    $registro.codigo_pdh = '0x{0:X8}' -f $codigo
                    if ($valor.Status -ne [uint32]::MaxValue) {
                        $registro.cstatus_pdh = '0x{0:X8}' -f $valor.Status
                    }
                    if ($codigo -eq 0 -and $valor.Status -in 0, 1 -and
                        -not [double]::IsNaN($valor.Numero) -and -not [double]::IsInfinity($valor.Numero)) {
                        $registro.status = 'ok'
                        $registro.valor = $valor.Numero
                    } else {
                        $registro.status = Get-StatusPdh $codigo
                        if ($registro.status -eq 'leitura_invalida' -and $null -ne $registro.cstatus_pdh) {
                            $registro.status = Get-StatusPdh $valor.Status
                        }
                    }
                }
                Write-Registro $registro
            }

            $preparar = $codigoConsulta -ne 0
            $anterior = $instante
            $alvo = $inicio + $frequencia
            $agora = [Diagnostics.Stopwatch]::GetTimestamp()
            if ($alvo -le $agora) {
                # Pula prazos vencidos sem fazer leituras em rajada para compensar.
                $alvo += (1 + [long][Math]::Floor(($agora - $alvo) / [double]$frequencia)) * $frequencia
            }
        }
    } finally {
        if ($consulta -ne [IntPtr]::Zero) { [void][DockerVmmPdh]::PdhCloseQuery($consulta) }
    }
}

$destino = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($Saida)
$arquivo = [IO.File]::Open($destino, [IO.FileMode]::CreateNew, [IO.FileAccess]::Write)
try {
    $gravador = [IO.StreamWriter]::new($arquivo, [Text.UTF8Encoding]::new($false))
    try {
        $gravador.AutoFlush = $true
        Write-Registro @{
            tipo = 'inicio'; modo = $PSCmdlet.ParameterSetName
            epoch_ms = [DateTimeOffset]::UtcNow.ToUnixTimeMilliseconds()
            monotonic_ticks = [Diagnostics.Stopwatch]::GetTimestamp()
            monotonic_hz = [Diagnostics.Stopwatch]::Frequency
            amostras_pedidas = if ($PSCmdlet.ParameterSetName -eq 'Coleta') { $Amostras }
            powershell = $PSVersionTable.PSVersion.ToString(); cultura = (Get-Culture).Name
            cultura_ui = (Get-UICulture).Name
        }
        if ($PSCmdlet.ParameterSetName -eq 'Inventario') { Write-Inventario } else { Write-Coleta }
        Write-Registro @{ tipo = 'fim'; epoch_ms = [DateTimeOffset]::UtcNow.ToUnixTimeMilliseconds() }
    } finally {
        $gravador.Dispose()
    }
} finally {
    $arquivo.Dispose()
}
