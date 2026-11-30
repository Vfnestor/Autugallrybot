import httpx

from app.services.judging.base import (
    InvalidResponseError,
    JudgeError,
    JudgeProvider,
    raise_for_http_status,
)


class GeminiProvider(JudgeProvider):
    name = "gemini"
    BASE_URL = "https://generativelanguage.googleapis.com/v1beta"

    def __init__(self, api_key, model, timeout):
        super().__init__(model)
        self.api_key = api_key
        self.timeout = timeout

    async def _request(self, system_prompt, user_prompt, image_b64, mime_type):
        url = f"{self.BASE_URL}/models/{self.model}:generateContent"
        payload = {
            "systemInstruction": {"parts": [{"text": system_prompt}]},
            "contents": [
                {
                    "role": "user",
                    "parts": [
                        {"text": user_prompt},
                        {"inlineData": {"mimeType": mime_type, "data": image_b64}},
                    ],
                }
            ],
            "generationConfig": {
                "temperature": 0.2,
                "responseMimeType": "application/json",
            },
        }
        headers = {
            "x-goog-api-key": self.api_key,
            "Content-Type": "application/json",
        }

        try:
            async with httpx.AsyncClient(timeout=self.timeout) as client:
                response = await client.post(url, headers=headers, json=payload)
        except httpx.TimeoutException:
            raise JudgeError("gemini: زمان پاسخ تمام شد.")
        except httpx.HTTPError as error:
            raise JudgeError(f"gemini: خطای شبکه ({type(error).__name__}).")

        raise_for_http_status(response, "gemini")

        try:
            data = response.json()
            parts = data["candidates"][0]["content"]["parts"]
            return "".join(part.get("text", "") for part in parts)
        except (KeyError, IndexError, TypeError, ValueError):
            raise InvalidResponseError("gemini: پاسخ خالی یا مسدودشده است.")