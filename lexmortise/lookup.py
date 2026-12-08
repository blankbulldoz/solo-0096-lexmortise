from .faults import Rejected
from .graph import terminals


class Lookup:
    def __init__(self, bundle, language):
        if not isinstance(language, str) or language not in bundle.languages:
            raise Rejected('requested_language')
        self.endpoints = terminals(bundle.entries)
        self.source = bundle.languages[0]
        self.language = language

    def get(self, key):
        endpoint = self.endpoints.get(key)
        if endpoint is None:
            return None
        values = dict(endpoint.texts)
        selected = self.language if self.language in values else self.source
        return dict(key=key, terminal=endpoint.key, language=selected, text=values[selected],
                    fallback=selected != self.language)
