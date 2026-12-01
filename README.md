# Chat izipay
Chatbot Gen AI – POC de **Izi**, el asistente virtual que resuelve las dudas de los comercios
sobre productos y servicios de Izipay. El canal final es **WhatsApp**; esta app Streamlit
sirve para probar y evaluar el asistente.

## Ejecutar

```bash
pip install -r requirements.txt
streamlit run izipay_chat.py
```

## Vistas

| Vista | Para qué sirve |
|---|---|
| 📱 **WhatsApp** | Simula lo que verá el comercio: burbujas, formato de WhatsApp (`*negrita*`, `_cursiva_`), botones de respuesta, derivación a asesor y cierre con encuesta. |
| 🔍 **Evaluador** | Muestra la respuesta original del modelo y, por turno: latencia, traza, fuentes, flags (`transfer`, `finish`, `satisfaction`) y alertas de formato para WhatsApp. |

En ambas vistas se puede calificar cada respuesta (👍/👎) y exportar la sesión
(CSV o JSON) desde **📊 Evaluación de la sesión** en la barra lateral.

## Temáticas

Se configuran en el diccionario `TEMATICAS` de `izipay_chat.py` (nombre, base de conocimiento,
endpoint y preguntas sugeridas) y se agrupan en `CATEGORIAS`. Al iniciar, la app valida que el
menú respete los límites de WhatsApp (máx. 10 filas por lista, títulos ≤ 24 caracteres,
máx. 3 botones de ≤ 20 caracteres).

> En la solución final, la temática se resolverá por **detección de intención**; el menú por
> categorías es solo para el POC.
