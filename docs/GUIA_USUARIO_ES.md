# Wamedia: conserva tus recuerdos de WhatsApp

Wamedia extrae fotos, vídeos y GIF disponibles en una copia cifrada de Finder, te ayuda a elegir qué conservar y guarda copias verificadas en Fotos de Apple o en una carpeta. **No borra nada de WhatsApp.** La versión 0.17 es un candidato local de desarrollo, todavía sin firma Developer ID ni notarización para distribución pública.

## Elegir el idioma

Pulsa el globo o **Wamedia → Idioma / Language…**, elige **Español** y aplica cuando no haya operaciones ni visores de revisión activos. Se recuerda la elección. Las decisiones, grupos, progreso y comprobantes siguen guardados. Los diálogos de permisos de macOS pueden usar el idioma del sistema.

## Extraer o reanudar

Crea una copia cifrada completa del iPhone con Finder. En Wamedia elige un archivo o **Nuevo archivo** y entra en **Extraer de WhatsApp**. Selecciona la carpeta concreta que contiene `Manifest.db`, introduce la contraseña localmente y pulsa **Leer copia / reanudar**. La contraseña no se guarda.

Elige un lote, todos los pendientes o los fallidos y pendientes. **Preparar exportación** muestra el plan; **Exportar y verificar** escribe y relee cada archivo. **Pausar** conserva los archivos verificados. Reanuda con la misma copia sin cambios. Las referencias ausentes, no compatibles y fallidas quedan indicadas: extraer todo lo disponible no significa recuperar todos los adjuntos históricos de WhatsApp.

## Comparar con Fotos de Apple e iCloud

Pulsa **Comparar con Fotos** y concede acceso completo cuando lo solicite macOS. La comparación es de solo lectura. Puedes permitir expresamente la descarga de originales de iCloud; puede consumir red, tiempo y espacio en el Mac.

- **Ya están en Fotos**: coincide un recurso completo por tamaño y SHA-256.
- **1. Elegir fotos**: no se ha encontrado una copia exacta dentro del alcance de la comprobación guardada.
- **Pendientes de comprobar**: la disponibilidad o cobertura no permitió concluir. Podrían estar en Fotos.
- **Sin coincidencia encontrada**: incluye tanto ausencias exactas comprobadas como pendientes.

Las imágenes editadas o recomprimidas pueden parecer iguales y tener bytes diferentes. Otras bibliotecas, contenido sin sincronizar y colecciones inaccesibles quedan fuera del alcance. Evita cambiar Fotos durante la lectura. **Informe detallado** muestra la fecha, evidencias y cobertura; tiene su propio selector de idioma.

## Elegir qué conservar

Usa el marcador de cada tarjeta o **Revisión rápida**. Las teclas no cambian con el idioma: **C** Conservar, **N** No conservar, **D** Duda, flechas para navegar, **⌘Z** Deshacer y Esc para volver a la galería. «No conservar» registra una decisión; no elimina el archivo. Las decisiones y el punto de reanudación se guardan tras cada acción correcta. Pulsa **Continuar** para retomar la revisión.

**Revisado hasta aquí…** muestra el tramo propuesto antes de marcar pendientes como No conservar. Mantiene las decisiones Conservar y Duda. Puedes deshacer el lote. Puedes guardar por sesiones sin esperar a terminar toda la revisión.

## Duplicados y sugerencias opcionales de IA

**Buscar duplicados…** propone fotos estáticas similares sin cambiar selecciones. **Ver grupos** permite comparar todas las variantes. Haz clic en la que prefieras (★) y confirma solo si son realmente la misma imagen. Por defecto se propone la de más píxeles, pero tu elección tiene prioridad. Confirmar o mantener separadas avanza al siguiente grupo. Los conflictos entre decisiones requieren revisión. Agrupar no borra originales.

La IA local es opcional y experimental. Sugiere posibles memes que puedes revisar en **Sugerencias de IA** u ocultar de la galería principal. No decide qué te importa ni elimina nada. Conservar y Duda siguen visibles. El entorno MLX/modelo revisado se instala aparte del motor principal; no uses las sugerencias para descartar recuerdos automáticamente.

## Guardar y verificar

Entra en **2. Revisar selección** y pulsa **3. Guardar en Fotos…** o **Guardar en una carpeta…**. Revisa el plan antes de confirmar. El guardado en Fotos comprueba duplicados de nuevo, reutiliza copias exactas y bloquea casos sin resolver. Cada copia nueva se relee y verifica. El guardado en carpeta busca duplicados exactos y no sobrescribe archivos existentes.

**Copias guardadas** muestra comprobantes de verificaciones anteriores. Por defecto se excluyen del siguiente lote de Fotos los ya verificados; desmarca la opción de pendientes para comprobarlos de nuevo. Si se interrumpe, reanuda en lugar de importar a ciegas. Una operación de Fotos con resultado incierto se reconcilia antes de repetirla.

Antes de limpiar manualmente el iPhone, resuelve copias fallidas o no verificadas, abre los recuerdos importantes guardados y prepara una copia de seguridad independiente. Una exportación local o un comprobante antiguo no demuestra una segunda copia independiente ni que iCloud haya terminado de sincronizar. Wamedia no elimina automáticamente archivos de WhatsApp.

## Si hay dudas

Pausa y consulta el estado o el informe. Para permisos de Fotos: **Ajustes del Sistema → Privacidad y seguridad → Fotos → Wamedia**. Conserva los códigos de error para diagnosticar; no publiques contraseñas de copias, rutas personales ni imágenes. Consulta [Idiomas](LOCALIZATION.md) para los límites técnicos y el [manual ampliado en catalán](GUIA_USUARI.md) para más explicaciones.
