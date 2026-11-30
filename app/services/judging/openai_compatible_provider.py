import httpx

from app.services.judging.base import (
    InvalidResponseError,
    JudgeError,
    JudgeProvider,
    ProviderUnavailableError,
    raise_for_http_status,
)


class OpenAICompatibleProvider(JudgeProvider):
    """Works with OpenRouter, OpenAI and any other /chat/completions API."""

    def __init__(self, name, base_url, api_key, model, timeout):
        super().__init__(model)
        self.name = name
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.timeout = timeout

    async def _request(self, system_prompt, user_prompt, image_b64, mime_type):
        url = f"{self.base_url}/chat/completions"
        payload = {
            "model": self.model,
            "temperature": 0.2,
            "messages": [
                {"role": "system", "content": system_prompt},
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": user_prompt},
                        {
                            "type": "image_url",
                            "image_url": {
                                "url": f"data:{mime_type};base64,{image_b64}"
                            },
                        },
                    ],
                },
            ],
        }
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }

        try:
            async with httpx.AsyncClient(timeout=self.timeout) as client:
                response = await client.post(url, headers=headers, json=payload)
        except httpx.TimeoutException:
            raise JudgeError(f"{self.name}: زمان پاسخ تمام شد.")
        except httpx.HTTPError as error:
            raise JudgeError(f"{self.name}: خطای شبکه ({type(error).__name__}).")

        raise_for_http_status(response, self.name)

        try:
            data = response.json()
        except ValueError:
            raise InvalidResponseError(f"{self.name}: پاسخ JSON نیست.")

        # Some gateways (OpenRouter) report errors inside a 200 response.
        error = data.get("error") if isinstance(data, dict) else None
        if error:
            code = error.get("code") if isinstance(error, dict) else None
            message = f"{self.name}: خطای سرویس ({code})"
            if code in (401, 402, 403, 404, 429):
                raise ProviderUnavailableError(message)
            raise JudgeError(message)

        try:
            content = data["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError):
            raise InvalidResponseError(f"{self.name}: پاسخ خالی است.")

        if isinstance(content, list):
            content = "".join(
                part.get("text", "") for part in content if isinstance(part, dict)
            )
        if not isinstance(content, str) or not content.strip():
            raise InvalidResponseError(f"{self.name}: پاسخ خالی است.")
        return content