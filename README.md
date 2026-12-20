# Control visual IA para Linux

MCP local para enviar movimientos, clics y teclado a una sesión gráfica de KDE Plasma Wayland. Incluye una interfaz Qt y usa el permiso explícito de escritorio remoto de KDE. **Estado: prototipo**, no una herramienta de acceso remoto ni un servicio desatendido al arranque.

## Qué hace

| Función | Estado |
|---|---|
| Todo el PC | Integración con el portal KDE RemoteDesktop. Se ha probado el arranque sin autorización y el rechazo de acciones; falta validar la concesión y la inyección nativa de principio a fin. |
| Una ventana | Deshabilitado. Compartir la imagen de una ventana no confina por sí solo ratón y teclado. |
| Prioridad humana | Cualquier entrada física pausa tres segundos desde el último evento. Espacio cancela la acción en curso. Escape termina el control y bloquea la reanudación. Probado con backend simulado y Qt aislado. |
| Recordar permiso | Implementado con el token revocable del portal v2, si este lo concede. Prueba local del almacenamiento y rotación; falta verificar la concesión y restauración en KDE real. |

El cursor del sistema es compartido: el portal genera entradas lógicas, no un segundo puntero independiente. Espacio y Escape también pueden llegar a la aplicación activa: el observador **no captura en exclusiva** el teclado.

## Instalar y arrancar

Requisitos: Linux de escritorio, KDE Wayland, Python 3, PyQt6, PyGObject, dbus-python, evdev, xdg-desktop-portal y xdg-desktop-portal-kde con el portal RemoteDesktop v2 para guardar el permiso. En Arch/CachyOS los módulos de Python se distribuyen como `python-pyqt6`, `python-gobject`, `python-dbus` y `python-evdev`. Prueba primero sin dar acceso al escritorio.

```bash
python3 -m unittest -v
QT_QPA_PLATFORM=offscreen python3 prueba_integracion_aislada.py
python3 visor.py
```

Para permitir la prioridad humana global, **revisa** `observer.py` antes de instalarlo:

```bash
sudo install -Dm755 observer.py /usr/local/libexec/mcp-control-visual-observer.py
```

El observador necesita permisos sobre los dispositivos físicos de entrada. Solo emite actividad, Espacio o Escape por una tubería local, no registra teclas ni texto, no intercepta el dispositivo y se cierra al terminar la sesión. No es un servicio persistente. El visor usa sudo no interactivo **solo si ya lo permite el sistema**; en caso contrario solicita permiso con polkit. No cambies las reglas de sudo para usarlo.

1. Abre `visor.py`, elige **Todo el PC** y pulsa **Autorizar control**.
2. Lee el diálogo nativo y elige qué conceder. Mantén el visor visible. Bloquear la sesión, ocultarlo o cerrarlo corta el control.
3. Si KDE concede **Recordar permiso**, el token queda en el directorio de estado del usuario con permisos 0600. Se rota cuando KDE lo devuelve. Para reutilizarlo, usa `python3 visor.py --reanudar`. Escape bloquea esa opción hasta una nueva activación manual. **Olvidar permiso guardado aquí** borra el token local y detiene el control.

## Configuración MCP

Sustituye la ruta absoluta por tu clon:

```toml
[mcp_servers.control_visual_ia]
command = "/usr/bin/python3"
args = ["/ruta/al/repositorio/protocol.py"]
```

Herramientas: `estado`, `mover_relativo` (dx/dy), `clic`, `escribir`, `tecla` y `cancelar`. Una sola acción de entrada a la vez. Sin socket de red, capturas, ejecución de comandos ni autenticación remota. El socket local es 0600 y comprueba el UID; **no lo expongas por HTTP, SSH ni un proxy**. Todo proceso con acceso a la misma cuenta es parte de la frontera de confianza. Usa solo clientes y modelos en los que confíes.

### Desinstalar

Cierra el visor y elimina la configuración del cliente MCP. Usa **Olvidar permiso** antes de retirar la aplicación. Retira manualmente el observador instalado y los archivos de este repositorio si ya no los necesitas. El portal sigue siendo el dueño de la autorización; retírala allí si procede.

- [Portal RemoteDesktop](https://flatpak.github.io/xdg-desktop-portal/docs/doc-org.freedesktop.portal.RemoteDesktop.html)
