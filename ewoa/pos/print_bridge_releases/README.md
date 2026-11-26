# Artefactos PrintBridge

Generar (desde `oceanic-print-bridge/`):

```bash
./scripts/build-all-releases.sh
```

## Qué ve el cliente

| Plataforma | Un solo paso |
|------------|----------------|
| **Windows** | `OceanicPrintBridge-Setup.exe` (doble clic). Si no hay .exe en el servidor: descomprimir ZIP y **`Instalar PrintBridge.bat`** (como administrador). |
| **Linux** | `oceanic-print-bridge-linux.run` |

No hace falta `run-setup`, `nssm` ni carpetas `deploy` para el usuario.

## Windows `.exe` (una vez por release)

En un PC **Windows 10/11** con Python 3:

```powershell
cd oceanic-print-bridge
powershell -ExecutionPolicy Bypass -File scripts/build-windows-installer.ps1
```

Copia el `.exe` generado a esta carpeta (`OceanicPrintBridge-Setup.exe`). El ERP lo ofrece antes que el ZIP.

Override directorio: `PRINT_BRIDGE_RELEASES_DIR` en settings tenant.
