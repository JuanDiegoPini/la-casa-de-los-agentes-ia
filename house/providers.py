
"""Agent House V3: Gemini + DeepSeek con respaldo A-F y presupuesto por temporada."""
from __future__ import annotations

import json
import logging
import os
import re
import threading
import time
from urllib import error, request
from urllib.parse import quote

logger = logging.getLogger("casa.providers")


class LLMError(RuntimeError):
    pass


class APIError(LLMError):
    def __init__(self, code, message):
        self.code = code
        super().__init__(f"HTTP {code}: {message[:260]}")


def parse_json(content):
    text = re.sub(
        r"^```(?:json)?\s*|\s*```$",
        "",
        str(content).strip(),
        flags=re.I
    )

    try:
        value = json.loads(text)
    except json.JSONDecodeError:
        start, end = text.find("{"), text.rfind("}")

        if start < 0 or end <= start:
            raise LLMError("La IA no devolvió un JSON válido")

        try:
            value = json.loads(text[start:end + 1])
        except json.JSONDecodeError as exc:
            raise LLMError("JSON inválido: " + str(exc)) from exc

    if not isinstance(value, dict):
        raise LLMError("La IA no devolvió un objeto JSON")

    return value


def post(url, headers, payload):
    body = json.dumps(
        payload,
        ensure_ascii=False
    ).encode("utf-8")

    timeout = max(
        5,
        min(45, int(os.getenv("API_TIMEOUT_SECONDS", "16")))
    )

    req = request.Request(
        url,
        data=body,
        headers={
            "Content-Type": "application/json",
            **headers
        },
        method="POST"
    )

    try:
        with request.urlopen(req, timeout=timeout) as response:
            return json.loads(
                response.read().decode("utf-8")
            )

    except error.HTTPError as exc:
        detail = exc.read().decode(
            "utf-8",
            errors="replace"
        )[:350]

        raise APIError(exc.code, detail) from exc

    except (TimeoutError, error.URLError, OSError) as exc:
        raise LLMError(
            "Error de conexión: " + str(exc)
        ) from exc

    except (UnicodeError, json.JSONDecodeError) as exc:
        raise LLMError(
            "La API devolvió una respuesta ilegible"
        ) from exc


class LLM:
    def __init__(self):
        self.gemini_key = os.getenv(
            "GEMINI_API_KEY", ""
        ).strip()

        self.deepseek_key = os.getenv(
            "DEEPSEEK_API_KEY", ""
        ).strip()

        self.gemini_model = os.getenv(
            "GEMINI_MODEL",
            "gemini-3.5-flash-lite"
        ).strip()

        self.deepseek_model = os.getenv(
            "DEEPSEEK_MODEL",
            "deepseek-flash"
        ).strip()

        self.gemini_backups = self._csv(
            "GEMINI_BACKUPS",
            "gemini-3.6-flash,gemini-3.7-flash,gemini-3.8-flash"
        )

        self.deepseek_backups = self._csv(
            "DEEPSEEK_BACKUPS",
            "deepseek-v4-pro"
        )

        self.cross_provider = (
            os.getenv("CROSS_PROVIDER_FALLBACK", "1") == "1"
        )

        self.max_attempts = max(
            1,
            min(
                6,
                int(os.getenv("FALLBACK_MAX_ATTEMPTS", "6"))
            )
        )

        self.max_requests = max(
            12,
            int(os.getenv("MAX_API_REQUESTS_PER_SEASON", "40"))
        )

        self.cooldown = max(
            10,
            int(os.getenv("FALLBACK_COOLDOWN_SECONDS", "75"))
        )

        self._cooldowns = {}
        self._disabled_providers = set()
        self._lock = threading.RLock()
        self._local = threading.local()

        self._stats = {
            "requests": 0,
            "success": 0,
            "failures": 0,
            "switches": 0
        }

    @staticmethod
    def _csv(name, default):
        return [
            s.strip()
            for s in os.getenv(name, default).split(",")
            if s.strip()
        ]

    def ready(self):
        return all(
            key and not key.startswith("PEGA_AQUI")
            for key in (
                self.gemini_key,
                self.deepseek_key
            )
        )

    def reset_season(self):
        """Reinicia el presupuesto de la temporada."""
        with self._lock:
            self._stats = {
                "requests": 0,
                "success": 0,
                "failures": 0,
                "switches": 0
            }

            self._cooldowns.clear()
            self._disabled_providers.clear()

    def stats(self):
        with self._lock:
            return dict(self._stats)

    def _chain(self, preferred):
        chains = {
            "Gemini": (
                [("Gemini", self.gemini_model)] +
                [
                    ("Gemini", model)
                    for model in self.gemini_backups
                ]
            ),
            "DeepSeek": (
                [("DeepSeek", self.deepseek_model)] +
                [
                    ("DeepSeek", model)
                    for model in self.deepseek_backups
                ]
            )
        }

        if preferred not in chains:
            raise LLMError(
                "Proveedor desconocido: " + str(preferred)
            )

        other = (
            "DeepSeek"
            if preferred == "Gemini"
            else "Gemini"
        )

        values = chains[preferred]

        if self.cross_provider:
            values = values + chains[other]

        # Evita probar dos veces el mismo identificador.
        return list(dict.fromkeys(values))

    def _run_model(
        self,
        provider,
        model,
        system,
        prompt,
        max_tokens
    ):
        if provider == "Gemini":
            url = (
                "https://generativelanguage.googleapis.com/"
                "v1beta/models/"
                + quote(model, safe="")
                + ":generateContent"
            )

            data = post(
                url,
                {"x-goog-api-key": self.gemini_key},
                {
                    "systemInstruction": {
                        "parts": [{"text": system}]
                    },
                    "contents": [{
                        "role": "user",
                        "parts": [{"text": prompt}]
                    }],
                    "generationConfig": {
                        "temperature": 0.85,
                        "maxOutputTokens": max_tokens,
                        "responseMimeType": "application/json"
                    }
                }
            )

            candidates = data.get("candidates") or []

            if not candidates:
                raise LLMError(
                    "Gemini no produjo candidatos"
                )

            parts = (
                candidates[0]
                .get("content", {})
                .get("parts") or []
            )

            content = "".join(
                p.get("text", "")
                for p in parts
            )

            usage = data.get("usageMetadata") or {}

            logger.info(
                "TOKENS %s | entrada=%s | salida=%s",
                model,
                usage.get("promptTokenCount", "?"),
                usage.get("candidatesTokenCount", "?")
            )

        else:
            data = post(
                "https://api.deepseek.com/chat/completions",
                {
                    "Authorization": (
                        "Bearer " + self.deepseek_key
                    )
                },
                {
                    "model": model,
                    "messages": [
                        {
                            "role": "system",
                            "content": (
                                system + " Responde JSON válido."
                            )
                        },
                        {
                            "role": "user",
                            "content": prompt
                        }
                    ],
                    "thinking": {
                        "type": "disabled"
                    },
                    "max_tokens": max_tokens,
                    "response_format": {
                        "type": "json_object"
                    }
                }
            )

            choices = data.get("choices") or []

            if not choices:
                raise LLMError(
                    "DeepSeek no produjo respuestas"
                )

            content = (
                choices[0]
                .get("message", {})
                .get("content", "")
            )

            usage = data.get("usage") or {}

            logger.info(
                "TOKENS %s | entrada=%s | salida=%s",
                model,
                usage.get("prompt_tokens", "?"),
                usage.get("completion_tokens", "?")
            )

        if not content:
            raise LLMError(
                "El modelo devolvió contenido vacío"
            )

        return parse_json(content)

    def generate(
        self,
        provider,
        system,
        prompt,
        max_tokens=240
    ):
        chain = self._chain(provider)

        tried = 0
        last_error = None

        for position, (service, model) in enumerate(
            chain,
            start=1
        ):
            with self._lock:
                blocked = (
                    service in self._disabled_providers
                )

                cooling = (
                    time.monotonic() <
                    self._cooldowns.get(
                        (service, model),
                        0
                    )
                )

                if blocked or cooling:
                    logger.info(
                        "PLAN %s OMITIDO | %s/%s | %s",
                        chr(64 + position),
                        service,
                        model,
                        (
                            "credenciales inválidas"
                            if blocked
                            else "en enfriamiento"
                        )
                    )
                    continue

                if tried >= self.max_attempts:
                    break

                if (
                    self._stats["requests"] >=
                    self.max_requests
                ):
                    raise LLMError(
                        "Presupuesto de solicitudes HTTP "
                        "agotado. No se harán más llamadas pagadas."
                    )

                self._stats["requests"] += 1

            tried += 1

            logger.info(
                "PLAN %s | %s/%s | intento HTTP %d/%d",
                chr(64 + position),
                service,
                model,
                tried,
                self.max_attempts
            )

            try:
                result = self._run_model(
                    service,
                    model,
                    system,
                    prompt,
                    max_tokens
                )

                with self._lock:
                    self._stats["success"] += 1

                    if tried > 1 or position > 1:
                        self._stats["switches"] += 1

                self._local.last_model = model
                self._local.last_provider = service

                logger.info(
                    "PLAN %s OK | %s/%s",
                    chr(64 + position),
                    service,
                    model
                )

                return result

            except APIError as exc:
                last_error = exc

                with self._lock:
                    self._stats["failures"] += 1

                    if exc.code in (401, 402, 403):
                        self._disabled_providers.add(service)
                    else:
                        delay = (
                            self.cooldown
                            if exc.code in (
                                408, 429, 500, 502, 503, 504
                            )
                            else 600
                        )

                        self._cooldowns[
                            (service, model)
                        ] = time.monotonic() + delay

                logger.warning(
                    "PLAN %s FALLÓ | %s/%s | HTTP %s | "
                    "siguiente alternativa",
                    chr(64 + position),
                    service,
                    model,
                    exc.code
                )

                # Un error de formato HTTP 400 puede afectar
                # a toda la solicitud; no se insiste.
                if exc.code == 400:
                    raise

            except LLMError as exc:
                last_error = exc

                with self._lock:
                    self._stats["failures"] += 1

                    self._cooldowns[
                        (service, model)
                    ] = time.monotonic() + self.cooldown

                logger.warning(
                    "PLAN %s FALLÓ | %s/%s | %s",
                    chr(64 + position),
                    service,
                    model,
                    exc
                )

        raise LLMError(
            "Ningún modelo disponible ("
            + str(tried)
            + " intentos HTTP). "
            + (
                str(last_error)
                if last_error
                else "Todos están temporalmente bloqueados."
            )
        )

    def test(self, provider):
        result = self.generate(
            provider,
            "Responde con JSON válido.",
            'Devuelve exactamente '
            '{"ok":true,"saludo":"Listo para entrar a la casa"}.',
            90
        )

        return {
            "ok": bool(result.get("ok")),
            "provider": provider,
            "model": getattr(
                self._local,
                "last_model",
                "desconocido"
            ),
            "effective_provider": getattr(
                self._local,
                "last_provider",
                provider
            ),
            "response": result
        }
