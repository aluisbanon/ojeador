---
description: Conecta El Ojeador a un bot de Telegram propio para avisos y aprobar propuestas
---

Usa la skill `ojeador`. Guía a la persona para tener su propio bot de Telegram, paso a paso:

1. En Telegram, abrir **@BotFather**, mandar `/newbot`, elegir nombre y copiar el token.
2. Guardar el token en el Llavero escribiéndolo ella misma con `!` delante (tú no debes verlo):
   `! security add-generic-password -U -a "$USER" -s ojeador-telegram-bot -w`
3. Mandarle cualquier mensaje a su bot **por privado** (no en un grupo: el bot solo atiende a su
   dueño en un chat privado) y sacar su chat_id sin que el token salga en pantalla:
   `python3 ~/.ojeador/scripts/notify.py --buscar-chat`
   y guardarlo también en el Llavero:
   `! security add-generic-password -U -a "$USER" -s ojeador-telegram-chat -w`
   No abras la URL de `getUpdates` en el navegador: el token quedaría en el historial.
4. Probar: `python3 ~/.ojeador/scripts/notify.py --prueba "Hola desde El Ojeador"` y comprobar que llega.
5. Para que el bot responda siempre, instalar las tareas con `/ojeador:automatico`.

Recuérdale que el bot solo atiende a su chat_id y que los mensajes pasan por los servidores de Telegram.
