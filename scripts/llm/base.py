from dataclasses import dataclass, field

import requests


@dataclass(frozen=True)
class Provider:
    name: str
    model: str
    url: str
    key: str = field(repr=False)

    def post(self, headers, body, charge):
        charge(self.name)
        response = requests.post(self.url, headers=headers, json=body, timeout=30,
                                 allow_redirects=False)
        response.raise_for_status()
        return response.json()

    def complete(self, prompt, schema, charge):
        raise NotImplementedError
