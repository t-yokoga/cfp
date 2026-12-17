import json

import requests

from .base import Provider


class Compatible(Provider):
    def complete(self, prompt, schema, charge):
        headers = {"Authorization": f"Bearer {self.key}"}
        body = {
            "model": self.model,
            "messages": [{"role": "user", "content": prompt}],
            "response_format": {"type": "json_schema", "json_schema": {
                "name": "ExtractionResult", "strict": True, "schema": schema}},
        }
        try:
            result = self.post(headers, body, charge)
        except requests.HTTPError as exc:
            detail = exc.response.text.lower()
            if exc.response.status_code not in (400, 422) or not any(
                word in detail for word in ("json_schema", "response_format", "json schema")
            ):
                raise
            body["response_format"] = {"type": "json_object"}
            body["messages"][0]["content"] += "\nRequired JSON schema: " + json.dumps(schema)
            result = self.post(headers, body, charge)
        return result["choices"][0]["message"]["content"]
