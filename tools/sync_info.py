#!/usr/bin/env python3
"""Write the parameter descriptions and output schemas of info.json from the pydantic models.

  python tools/sync_info.py           update info.json
  python tools/sync_info.py --check   exit 1 when info.json is out of date (the tests run this)
"""
import importlib
import json
import sys
import types
from pathlib import Path
from typing import get_args, get_origin

from pydantic import BaseModel

PACKAGE = Path(__file__).resolve().parent.parent / 'exchange-online-powershell'


def load_models():
    package = types.ModuleType('exo_sync')
    package.__path__ = [str(PACKAGE)]
    sys.modules['exo_sync'] = package
    return importlib.import_module('exo_sync.typed.models').OPERATION_MODELS


def sample(annotation):
    """The empty sample FortiSOAR shows for an output: {} per model, [..] per list, "" per value."""
    if isinstance(annotation, type) and issubclass(annotation, BaseModel):
        return {name: sample(field.annotation) for name, field in annotation.model_fields.items()}
    inner = [a for a in get_args(annotation) if a is not type(None)]
    if get_origin(annotation) is list:
        shape = sample(inner[0]) if inner else ''
        return [shape] if isinstance(shape, dict) and shape else []
    return sample(inner[0]) if inner else ''


def synced(info, models):
    for operation in info['operations']:
        inputs, output = models[operation['operation']]
        operation['output_schema'] = sample(output)
        for parameter in operation['parameters']:
            parameter['description'] = inputs.model_fields[parameter['name']].description
    return info


def main():
    path = PACKAGE / 'info.json'
    text = path.read_text(encoding='utf-8')
    new = json.dumps(synced(json.loads(text), load_models()), indent=2, ensure_ascii=False) + '\n'
    if '--check' in sys.argv:
        return 0 if new == text else 'info.json is out of date: run python tools/sync_info.py'
    path.write_text(new, encoding='utf-8')
    return 0


if __name__ == '__main__':
    sys.exit(main())
