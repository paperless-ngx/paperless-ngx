from rest_framework.exceptions import ParseError
from rest_framework.parsers import JSONParser


class ObjectJSONParser(JSONParser):
    """
    DRF accepts any JSON document as a request body. The views and serializers here
    read the body as a mapping, so a top level list or scalar (or null) would end in
    a server error. Reject it as the malformed request it is.
    """

    def parse(self, stream, media_type=None, parser_context=None):
        data = super().parse(stream, media_type, parser_context)
        if not isinstance(data, dict):
            raise ParseError("The request body must be a JSON object.")
        return data
