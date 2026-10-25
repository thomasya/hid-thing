param(
    [string]$MacAddress = ""
)

Add-Type -AssemblyName System.Runtime.WindowsRuntime
$asTaskGeneric = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object { 
    $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.IsGenericMethod 
})[0]

function Await-WinRt($asyncOp, $type) {
    $m = $asTaskGeneric.MakeGenericMethod($type)
    $task = $m.Invoke($null, @($asyncOp))
    $task.Wait()
    return $task.Result
}

[Windows.Devices.Enumeration.DeviceInformation, Windows.Devices.Enumeration, ContentType = WindowsRuntime] | Out-Null
[Windows.Devices.Bluetooth.BluetoothDevice, Windows.Devices.Bluetooth, ContentType = WindowsRuntime] | Out-Null
[Windows.Devices.Bluetooth.BluetoothLEDevice, Windows.Devices.Bluetooth, ContentType = WindowsRuntime] | Out-Null

# 1. Unpair all Classic matching Car Thing (or optional MacAddress)
$selector = [Windows.Devices.Bluetooth.BluetoothDevice]::GetDeviceSelector()
$devices = Await-WinRt ([Windows.Devices.Enumeration.DeviceInformation]::FindAllAsync($selector)) ([Windows.Devices.Enumeration.DeviceInformationCollection])
foreach ($d in $devices) {
    if ($d.Name -match 'Car Thing' -or ($MacAddress -and $d.Id -match [regex]::Escape($MacAddress))) {
        Write-Host "Unpairing Classic: $($d.Name) ($($d.Id))..."
        $res = Await-WinRt ($d.Pairing.UnpairAsync()) ([Windows.Devices.Enumeration.DeviceUnpairingResult])
        Write-Host "Result: $($res.Status)"
    }
}

# 2. Unpair all LE matching Car Thing (or optional MacAddress)
$le_selector = [Windows.Devices.Bluetooth.BluetoothLEDevice]::GetDeviceSelector()
$le_devices = Await-WinRt ([Windows.Devices.Enumeration.DeviceInformation]::FindAllAsync($le_selector)) ([Windows.Devices.Enumeration.DeviceInformationCollection])
foreach ($d in $le_devices) {
    if ($d.Name -match 'Car Thing' -or ($MacAddress -and $d.Id -match [regex]::Escape($MacAddress))) {
        Write-Host "Unpairing LE: $($d.Name) ($($d.Id))..."
        $res = Await-WinRt ($d.Pairing.UnpairAsync()) ([Windows.Devices.Enumeration.DeviceUnpairingResult])
        Write-Host "Result: $($res.Status)"
    }
}

Write-Host "Done unpairing."
