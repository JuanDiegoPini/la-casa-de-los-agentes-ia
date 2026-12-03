# La Casa de los Agentes IA

Proyecto de Sistemas Inteligentes de la Universidad El Bosque. La aplicación simula un episodio de convivencia entre cuatro personajes. Cada uno conversa con los demás, reacciona a eventos del presentador y vota en privado para eliminar a un participante. El navegador muestra la convivencia y revela el resultado al cierre del episodio.

## Cómo funciona

- `house/engine.py` coordina las intervenciones, los eventos del presentador, la votación y los confesionarios. Los episodios se configuran para dos o seis minutos.
- `house/providers.py` conecta con Gemini y DeepSeek. Alex y Valeria usan Gemini como proveedor principal. Dante y Luna usan DeepSeek. El adaptador administra reintentos, modelos de respaldo y un límite de solicitudes por episodio.
- `house/rag.py` aplica BM25 a las reglas de la casa y a los recuerdos guardados en SQLite. Cada personaje recibe los eventos públicos y sus propios recuerdos privados.
- `mcp_server.py` expone herramientas para consultar recuerdos, reglas y estado público, registrar votos y guardar confesionarios. El motor se comunica con el servidor MCP local por `stdio` mediante JSON-RPC.
- Los módulos `house/rl_*.py` entrenan una política de Q-Learning en un simulador local. La política elige entre cooperar, negociar, confrontar u observar y pasa esa sugerencia al motor antes de cada intervención.
- `web/` contiene la interfaz en HTML, CSS y JavaScript. Desde el panel **Tras cámaras** se pueden revisar trazas de RAG, MCP y Q-Learning, y exportar el episodio terminado como JSON.

## Ejecutar en local

El servidor usa la biblioteca estándar de Python y se ejecuta con Python 3.9 o posterior. La interfaz se abre en el navegador.

1. Si aún no tienes un `.env`, crea uno a partir de `.env.example` con `Copy-Item .env.example .env` en PowerShell o `cp .env.example .env` en macOS y Linux.
2. Coloca tus propias claves en `GEMINI_API_KEY` y `DEEPSEEK_API_KEY`. Selecciona modelos disponibles para tus cuentas con `GEMINI_MODEL` y `DEEPSEEK_MODEL` si hace falta.
3. Inicia la aplicación con `py -3 app.py` en Windows o `python3 app.py` en macOS y Linux. En Windows también puedes ejecutar `INICIAR_WINDOWS.bat`.
4. Abre `http://127.0.0.1:8765`, elige la duración y comienza el episodio.

Puedes abrir el panel **Tras cámaras** y entrenar o evaluar Q-Learning con el episodio detenido. El entrenamiento utiliza el simulador local y la evaluación compara la política aprendida con una política aleatoria.

## Pruebas

```bash
python -m unittest discover -s tests -v
```

La suite cubre la orquestación de episodios con modelos simulados, la separación de recuerdos, la votación privada por MCP, el flujo de Q-Learning y la estructura de la interfaz. Usa `py -3` en Windows o `python3` en macOS y Linux si tu ejecutable de Python tiene ese nombre.
