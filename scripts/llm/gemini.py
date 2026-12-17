from urllib.parse import quote

from .base import Provider


class Gemini(Provider):
    def __init__(self, model, key):
        name = quote(model.removeprefix("models/"), safe="")
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{name}:generateContent"
        super().__init__("gemini", model, url, key)

    def complete(self, prompt, schema, charge):
        body = {
            "contents": [{"role": "user", "parts": [{"text": prompt}]}],
            "generationConfig": {"responseMimeType": "application/json",
                                 "responseJsonSchema": schema},
        }
        data = self.post({"x-goog-api-key": self.key}, body, charge)
        parts = data["candidates"][0]["content"]["parts"]
        return "".join(part["text"] for part in parts if not part.get("thought"))
