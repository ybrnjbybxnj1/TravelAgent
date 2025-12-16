import json
from datetime import date, datetime
from typing import Any


def json_serial(obj: Any) -> str:
    if isinstance(obj, (datetime, date)):
        return obj.isoformat()
    raise TypeError(f"Type {type(obj)} not serializable")


def safe_json_dumps(obj: Any, **kwargs) -> str:
    return json.dumps(obj, default=json_serial, **kwargs)
