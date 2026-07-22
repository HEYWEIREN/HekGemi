import argparse
import json
import re
from pathlib import Path
from typing import Any

PRIMITIVE_TS = {
    "string": "string",
    "integer": "number",
    "number": "number",
    "boolean": "boolean",
    "unknown": "unknown",
    "null": "null",
}
PRIMITIVE_PYTHON = {
    "string": "str",
    "integer": "int",
    "number": "float",
    "boolean": "bool",
    "unknown": "Any",
    "null": "None",
}
PRIMITIVE_SCHEMA = {
    "string": {"type": "string"},
    "integer": {"type": "integer"},
    "number": {"type": "number"},
    "boolean": {"type": "boolean"},
    "unknown": {},
    "null": {"type": "null"},
}


def quoted(values: list[str], separator: str) -> str:
    return separator.join(json.dumps(value) for value in values)


def pascal(value: str) -> str:
    words = []
    for token in re.split(r"[^A-Za-z0-9]+", value):
        words.extend(re.findall(r"[A-Z]+(?=[A-Z][a-z]|\d|$)|[A-Z]?[a-z]+|\d+", token))
    return "".join(word[0].upper() + word[1:] for word in words)


def type_parts(value: str) -> list[str]:
    return value.split("|")


def ts_type(value: str) -> str:
    parts = type_parts(value)
    if len(parts) > 1:
        return " | ".join(ts_type(part) for part in parts)
    if value.endswith("[]"):
        return f"Array<{ts_type(value[:-2])}>"
    return PRIMITIVE_TS.get(value, value)


def python_type(value: str) -> str:
    parts = type_parts(value)
    if len(parts) > 1:
        return " | ".join(python_type(part) for part in parts)
    if value.endswith("[]"):
        return f"list[{python_type(value[:-2])}]"
    return PRIMITIVE_PYTHON.get(value, value)


def schema_type(value: str) -> dict[str, Any]:
    parts = type_parts(value)
    if len(parts) > 1:
        return {"anyOf": [schema_type(part) for part in parts]}
    if value.endswith("[]"):
        return {"type": "array", "items": schema_type(value[:-2])}
    return dict(PRIMITIVE_SCHEMA[value]) if value in PRIMITIVE_SCHEMA else {"$ref": f"#/$defs/{value}"}


def object_schema(fields: dict[str, str], *, additional: bool = False) -> dict[str, Any]:
    properties = {key.removesuffix("?"): schema_type(value) for key, value in fields.items()}
    required = [key for key in fields if not key.endswith("?")]
    result: dict[str, Any] = {"type": "object", "properties": properties, "additionalProperties": additional}
    if required:
        result["required"] = required
    return result


def ts_object(name: str, fields: dict[str, str], *, additional: bool = False) -> str:
    lines = [f"export type {name} = {{"]
    for key, value in fields.items():
        optional = key.endswith("?")
        lines.append(f"  {key.removesuffix('?')}{'?' if optional else ''}: {ts_type(value)};")
    if additional:
        lines.append("  [key: string]: unknown;")
    lines.append("};")
    return "\n".join(lines)


def python_object(name: str, fields: dict[str, str]) -> str:
    lines = [f"class {name}(TypedDict):"]
    if not fields:
        lines.append("    pass")
    for key, value in fields.items():
        annotation = python_type(value)
        if key.endswith("?"):
            annotation = f"NotRequired[{annotation}]"
        lines.append(f"    {key.removesuffix('?')}: {annotation}")
    return "\n".join(lines)


def python_variants(name: str, variants: list[dict[str, Any]]) -> list[str]:
    lines = []
    names = []
    for variant in variants:
        variant_name = f"{name}{pascal(variant['type'])}"
        names.append(variant_name)
        lines.extend([f"class {variant_name}(TypedDict):", f"    type: Literal[{variant['type']!r}]"])
        for key, value in variant.get("fields", {}).items():
            annotation = python_type(value)
            if key.endswith("?"):
                annotation = f"NotRequired[{annotation}]"
            lines.append(f"    {key.removesuffix('?')}: {annotation}")
        lines.append("")
    lines.extend([f"{name}: TypeAlias = {' | '.join(names)}", ""])
    return lines


def ts_variants(name: str, variants: list[dict[str, Any]]) -> str:
    values = []
    for variant in variants:
        fields = [f"type: {variant['type']!r};"]
        for key, value in variant.get("fields", {}).items():
            fields.append(f"{key.removesuffix('?')}{'?' if key.endswith('?') else ''}: {ts_type(value)};")
        values.append("{ " + " ".join(fields) + " }")
    return f"export type {name} = " + " | ".join(values) + ";"


def variants_schema(variants: list[dict[str, Any]]) -> dict[str, Any]:
    schemas = []
    for variant in variants:
        fields = variant.get("fields", {})
        schema = object_schema(fields | {"type": "string"})
        schema["properties"]["type"] = {"const": variant["type"]}
        schemas.append(schema)
    return {"oneOf": schemas}


def generated_types(spec: dict[str, Any]) -> tuple[str, str, dict[str, Any]]:
    methods = list(spec["requests"])
    client_notifications = spec.get("clientNotifications", {})
    server_requests = spec.get("serverRequests", {})
    server_notifications = spec.get("serverNotifications", {})
    notifications = spec["notifications"]
    item_types = spec["itemTypes"]
    runtime_types = dict(spec["types"]) | {
        "EventType": {"enum": notifications},
        "ItemType": {"enum": item_types},
    }
    result_types = {}
    for method, definition in spec["requests"].items():
        result = definition.get("result", {})
        result_types[method] = result if isinstance(result, str) else f"{pascal(method)}Response"
        if not isinstance(result, str):
            runtime_types[result_types[method]] = {"fields": result}
    server_request_result_types = {}
    for method, definition in server_requests.items():
        result = definition.get("result", {})
        server_request_result_types[method] = (
            result if isinstance(result, str) else f"{pascal(method)}Response"
        )
        if not isinstance(result, str):
            runtime_types[server_request_result_types[method]] = {"fields": result}
    python = [
        '"""Generated from protocol/v2.json. Do not edit."""',
        "",
        "from typing import Any, Literal, TypeAlias",
        "",
        "from typing_extensions import NotRequired, TypedDict",
        "",
        f'PROTOCOL_VERSION: Literal[{json.dumps(spec["version"])}] = {json.dumps(spec["version"])}',
        f"PROTOCOL_TYPE_DEFINITIONS: dict[str, dict[str, Any]] = {runtime_types!r}",
        "RequestId: TypeAlias = int | str",
        "RpcMethod = Literal[",
        *(f"    {json.dumps(method)}," for method in methods),
        "]",
        "ClientNotificationMethod = Literal[",
        *(f"    {json.dumps(method)}," for method in client_notifications),
        "]",
        "ServerNotificationMethod = Literal[",
        *(f"    {json.dumps(method)}," for method in server_notifications),
        "]",
        "ServerRequestMethod = Literal[",
        *(f"    {json.dumps(method)}," for method in server_requests),
        "]",
        "EventType = Literal[",
        *(f"    {json.dumps(event)}," for event in notifications),
        "]",
        "ItemType = Literal[",
        *(f"    {json.dumps(item_type)}," for item_type in item_types),
        "]",
        "",
    ]
    typescript = [
        "// Generated from protocol/v2.json. Do not edit.",
        f'export const PROTOCOL_VERSION = {json.dumps(spec["version"])} as const;',
        "export type RequestId = number | string;",
        f"export type RpcMethod = {quoted(methods, ' | ')};",
        f"export type ClientNotificationMethod = {quoted(list(client_notifications), ' | ')};",
        f"export type ServerNotificationMethod = {quoted(list(server_notifications), ' | ')};",
        f"export type ServerRequestMethod = {quoted(list(server_requests), ' | ')};",
        f"export type EventType = {quoted(notifications, ' | ')};",
        f"export type ItemType = {quoted(item_types, ' | ')};",
        "",
    ]
    definitions: dict[str, Any] = {}

    type_definitions = list(spec["types"].items())
    ordered_types = [item for item in type_definitions if "enum" in item[1] or "map" in item[1]] + [
        item for item in type_definitions if "enum" not in item[1] and "map" not in item[1]
    ]
    for name, definition in ordered_types:
        if values := definition.get("enum"):
            python.extend([f"{name}: TypeAlias = Literal[", *(f"    {json.dumps(value)}," for value in values), "]", ""])
            typescript.extend([f"export type {name} = {quoted(values, ' | ')};", ""])
            definitions[name] = {"type": "string", "enum": values}
        elif "map" in definition:
            value_type = python_type(definition["map"])
            if definition["map"] in spec["types"]:
                value_type = json.dumps(value_type)
            python.extend([f"{name}: TypeAlias = dict[str, {value_type}]", ""])
            typescript.extend([f"export type {name} = Record<string, {ts_type(definition['map'])}>;", ""])
            definitions[name] = {"type": "object", "additionalProperties": schema_type(definition["map"])}
        elif variants := definition.get("variants"):
            python.extend(python_variants(name, variants))
            typescript.extend([ts_variants(name, variants), ""])
            definitions[name] = variants_schema(variants)
        else:
            fields = definition.get("fields", {})
            python.extend([python_object(name, fields), ""])
            typescript.extend([ts_object(name, fields, additional=bool(definition.get("additional"))), ""])
            definitions[name] = object_schema(fields, additional=bool(definition.get("additional")))

    request_names = []
    for method, definition in spec["requests"].items():
        base = pascal(method)
        params_name = f"{base}Params"
        response_name = f"{base}Response"
        request_name = f"{base}Request"
        params = definition.get("params", {})
        result = definition.get("result", {})
        python.extend([python_object(params_name, params), ""])
        typescript.extend([ts_object(params_name, params, additional=bool(definition.get("paramsAdditional"))), ""])
        definitions[params_name] = object_schema(params, additional=bool(definition.get("paramsAdditional")))
        if isinstance(result, str):
            python.extend([f"{response_name}: TypeAlias = {python_type(result)}", ""])
            typescript.extend([f"export type {response_name} = {ts_type(result)};", ""])
            definitions[response_name] = schema_type(result)
        else:
            python.extend([python_object(response_name, result), ""])
            typescript.extend([ts_object(response_name, result), ""])
            definitions[response_name] = object_schema(result)
        python.extend(
            [
                f"class {request_name}(TypedDict):",
                f"    method: Literal[{json.dumps(method)}]",
                "    id: RequestId",
                f"    params: {params_name}",
                "",
            ]
        )
        definitions[request_name] = {
            "type": "object",
            "properties": {
                "method": {"const": method},
                "id": {"anyOf": [{"type": "integer"}, {"type": "string"}]},
                "params": {"$ref": f"#/$defs/{params_name}"},
            },
            "required": ["method", "id", "params"],
            "additionalProperties": False,
        }
        request_names.append(request_name)

    server_request_names = []
    for method, definition in server_requests.items():
        base = pascal(method)
        params_name = f"{base}Params"
        response_name = f"{base}Response"
        request_name = f"{base}ServerRequest"
        params = definition.get("params", {})
        result = definition.get("result", {})
        python.extend([python_object(params_name, params), ""])
        typescript.extend([ts_object(params_name, params), ""])
        definitions[params_name] = object_schema(params)
        if isinstance(result, str):
            python.extend([f"{response_name}: TypeAlias = {python_type(result)}", ""])
            typescript.extend([f"export type {response_name} = {ts_type(result)};", ""])
            definitions[response_name] = schema_type(result)
        else:
            python.extend([python_object(response_name, result), ""])
            typescript.extend([ts_object(response_name, result), ""])
            definitions[response_name] = object_schema(result)
        python.extend(
            [
                f"class {request_name}(TypedDict):",
                f"    method: Literal[{json.dumps(method)}]",
                "    id: RequestId",
                f"    params: {params_name}",
                "",
            ]
        )
        definitions[request_name] = {
            "type": "object",
            "properties": {
                "method": {"const": method},
                "id": {"anyOf": [{"type": "integer"}, {"type": "string"}]},
                "params": {"$ref": f"#/$defs/{params_name}"},
            },
            "required": ["method", "id", "params"],
            "additionalProperties": False,
        }
        server_request_names.append(request_name)

    client_notification_names = []
    for method, definition in client_notifications.items():
        base = pascal(method)
        params_name = f"{base}Params"
        notification_name = f"{base}Notification"
        params = definition.get("params", {})
        python.extend([python_object(params_name, params), ""])
        typescript.extend([ts_object(params_name, params), ""])
        definitions[params_name] = object_schema(params)
        python.extend(
            [
                f"class {notification_name}(TypedDict):",
                f"    method: Literal[{json.dumps(method)}]",
                f"    params: {params_name}",
                "",
            ]
        )
        definitions[notification_name] = {
            "type": "object",
            "properties": {"method": {"const": method}, "params": {"$ref": f"#/$defs/{params_name}"}},
            "required": ["method", "params"],
            "additionalProperties": False,
        }
        client_notification_names.append(notification_name)

    server_notification_names = []
    for method, definition in server_notifications.items():
        base = pascal(method)
        params_name = f"{base}NotificationParams"
        notification_name = f"{base}ServerNotification"
        params = definition.get("params", {})
        python.extend([python_object(params_name, params), ""])
        typescript.extend([ts_object(params_name, params), ""])
        definitions[params_name] = object_schema(params)
        python.extend(
            [
                f"class {notification_name}(TypedDict):",
                f"    method: Literal[{json.dumps(method)}]",
                f"    params: {params_name}",
                "",
            ]
        )
        definitions[notification_name] = {
            "type": "object",
            "properties": {"method": {"const": method}, "params": {"$ref": f"#/$defs/{params_name}"}},
            "required": ["method", "params"],
            "additionalProperties": False,
        }
        server_notification_names.append(notification_name)

    python.extend(
        [
            "RpcRequest: TypeAlias = (",
            *(f"    {name}{' |' if index < len(request_names) - 1 else ''}" for index, name in enumerate(request_names)),
            ")",
            "ClientNotification: TypeAlias = (",
            *(
                f"    {name}{' |' if index < len(client_notification_names) - 1 else ''}"
                for index, name in enumerate(client_notification_names)
            ),
            ")",
            "ServerNotification: TypeAlias = (",
            *(
                f"    {name}{' |' if index < len(server_notification_names) - 1 else ''}"
                for index, name in enumerate(server_notification_names)
            ),
            ")",
            "ServerRequest: TypeAlias = (",
            *(
                f"    {name}{' |' if index < len(server_request_names) - 1 else ''}"
                for index, name in enumerate(server_request_names)
            ),
            ")",
            "ProtocolEvent: TypeAlias = Event",
            "RPC_METHODS: tuple[RpcMethod, ...] = (",
            *(f"    {json.dumps(method)}," for method in methods),
            ")",
            "RPC_PARAM_REQUIRED: dict[str, frozenset[str]] = {",
            *(
                f"    {json.dumps(method)}: frozenset({sorted(key for key in definition.get('params', {}) if not key.endswith('?'))!r}),"
                for method, definition in spec["requests"].items()
            ),
            "}",
            "RPC_PARAM_ALLOWED: dict[str, frozenset[str]] = {",
            *(
                f"    {json.dumps(method)}: frozenset({sorted(key.removesuffix('?') for key in definition.get('params', {}))!r}),"
                for method, definition in spec["requests"].items()
            ),
            "}",
            "RPC_PARAM_ADDITIONAL: frozenset[str] = frozenset(",
            "    [",
            *(f"        {json.dumps(method)}," for method, definition in spec["requests"].items() if definition.get("paramsAdditional")),
            "    ]",
            ")",
            "RPC_PARAM_TYPES: dict[str, dict[str, str]] = {",
            *(f"    {method!r}: {definition.get('params', {})!r}," for method, definition in spec["requests"].items()),
            "}",
            f"RPC_RESULT_TYPES: dict[str, str] = {result_types!r}",
            "",
            "def _matches_protocol_type(value: object, expected: str) -> bool:",
            "    if '|' in expected:",
            "        return any(_matches_protocol_type(value, option) for option in expected.split('|'))",
            "    if expected.endswith('[]'):",
            "        return isinstance(value, list) and all(_matches_protocol_type(item, expected[:-2]) for item in value)",
            "    if expected == 'unknown':",
            "        return True",
            "    if expected == 'null':",
            "        return value is None",
            "    if expected == 'boolean':",
            "        return isinstance(value, bool)",
            "    if expected == 'integer':",
            "        return isinstance(value, int) and not isinstance(value, bool)",
            "    if expected == 'number':",
            "        return isinstance(value, (int, float)) and not isinstance(value, bool)",
            "    if expected == 'string':",
            "        return isinstance(value, str)",
            "    definition = PROTOCOL_TYPE_DEFINITIONS.get(expected, {})",
            "    if enum := definition.get('enum'):",
            "        return value in enum",
            "    if item_type := definition.get('map'):",
            "        return isinstance(value, dict) and all(",
            "            _matches_protocol_type(item, item_type) for item in value.values()",
            "        )",
            "    if variants := definition.get('variants'):",
            "        if not isinstance(value, dict):",
            "            return False",
            "        variant = next((item for item in variants if item['type'] == value.get('type')), None)",
            "        if variant is None:",
            "            return False",
            "        fields = variant.get('fields', {})",
            "        required = {name for name in fields if not name.endswith('?')} | {'type'}",
            "        allowed = {name.removesuffix('?') for name in fields} | {'type'}",
            "        return required <= value.keys() <= allowed and all(",
            "            _matches_protocol_type(item, fields[name] if name in fields else fields[f'{name}?'])",
            "            for name, item in value.items()",
            "            if name != 'type'",
            "        )",
            "    if not isinstance(value, dict):",
            "        return False",
            "    fields = definition.get('fields', {})",
            "    required = {name for name in fields if not name.endswith('?')}",
            "    allowed = {name.removesuffix('?') for name in fields}",
            "    return (",
            "        required <= value.keys()",
            "        and (definition.get('additional') or value.keys() <= allowed)",
            "        and all(",
            "            _matches_protocol_type(item, fields[name] if name in fields else fields[f'{name}?'])",
            "            for name, item in value.items()",
            "            if name in allowed",
            "        )",
            "    )",
            "",
            "def _validate_protocol_value(value: object, expected: str, name: str) -> None:",
            "    if not _matches_protocol_type(value, expected):",
            "        raise ValueError(f\"param '{name}' must be {expected}\")",
            "",
            "def validate_rpc_params(method: str, params: object) -> None:",
            "    if method not in RPC_PARAM_REQUIRED:",
            "        return",
            "    if not isinstance(params, dict):",
            "        raise ValueError(\"params must be an object\")",
            "    if missing := RPC_PARAM_REQUIRED[method] - params.keys():",
            "        raise ValueError(f\"missing required params: {', '.join(sorted(missing))}\")",
            "    if method not in RPC_PARAM_ADDITIONAL and (unknown := params.keys() - RPC_PARAM_ALLOWED[method]):",
            "        raise ValueError(f\"unknown params: {', '.join(sorted(unknown))}\")",
            "    for name, value in params.items():",
            "        types = RPC_PARAM_TYPES[method]",
            "        key = name if name in types else f'{name}?'",
            "        if key in types:",
            "            _validate_protocol_value(value, types[key], name)",
            "",
            "def validate_rpc_result(method: str, result: object) -> None:",
            "    if expected := RPC_RESULT_TYPES.get(method):",
            "        if not _matches_protocol_type(result, expected):",
            "            raise ValueError(f\"result for '{method}' must be {expected}\")",
            "",
            "CLIENT_NOTIFICATION_PARAM_REQUIRED: dict[str, frozenset[str]] = {",
            *(
                f"    {json.dumps(method)}: frozenset({sorted(key for key in definition.get('params', {}) if not key.endswith('?'))!r}),"
                for method, definition in client_notifications.items()
            ),
            "}",
            "CLIENT_NOTIFICATION_PARAM_ALLOWED: dict[str, frozenset[str]] = {",
            *(
                f"    {json.dumps(method)}: frozenset({sorted(key.removesuffix('?') for key in definition.get('params', {}))!r}),"
                for method, definition in client_notifications.items()
            ),
            "}",
            "CLIENT_NOTIFICATION_PARAM_TYPES: dict[str, dict[str, str]] = {",
            *(f"    {method!r}: {definition.get('params', {})!r}," for method, definition in client_notifications.items()),
            "}",
            "",
            "def validate_client_notification_params(method: str, params: object) -> None:",
            "    if method not in CLIENT_NOTIFICATION_PARAM_REQUIRED:",
            "        raise ValueError(f\"unknown client notification: {method}\")",
            "    if not isinstance(params, dict):",
            "        raise ValueError(\"params must be an object\")",
            "    if missing := CLIENT_NOTIFICATION_PARAM_REQUIRED[method] - params.keys():",
            "        raise ValueError(f\"missing required params: {', '.join(sorted(missing))}\")",
            "    if unknown := params.keys() - CLIENT_NOTIFICATION_PARAM_ALLOWED[method]:",
            "        raise ValueError(f\"unknown params: {', '.join(sorted(unknown))}\")",
            "    for name, value in params.items():",
            "        types = CLIENT_NOTIFICATION_PARAM_TYPES[method]",
            "        _validate_protocol_value(value, types[name if name in types else f'{name}?'], name)",
            "",
            "SERVER_NOTIFICATION_PARAM_REQUIRED: dict[str, frozenset[str]] = {",
            *(
                f"    {json.dumps(method)}: frozenset({sorted(key for key in definition.get('params', {}) if not key.endswith('?'))!r}),"
                for method, definition in server_notifications.items()
            ),
            "}",
            "SERVER_NOTIFICATION_PARAM_ALLOWED: dict[str, frozenset[str]] = {",
            *(
                f"    {json.dumps(method)}: frozenset({sorted(key.removesuffix('?') for key in definition.get('params', {}))!r}),"
                for method, definition in server_notifications.items()
            ),
            "}",
            "SERVER_NOTIFICATION_PARAM_TYPES: dict[str, dict[str, str]] = {",
            *(f"    {method!r}: {definition.get('params', {})!r}," for method, definition in server_notifications.items()),
            "}",
            "",
            "def validate_server_notification_params(method: str, params: object) -> None:",
            "    if method not in SERVER_NOTIFICATION_PARAM_REQUIRED:",
            "        raise ValueError(f\"unknown server notification: {method}\")",
            "    if not isinstance(params, dict):",
            "        raise ValueError(\"params must be an object\")",
            "    if missing := SERVER_NOTIFICATION_PARAM_REQUIRED[method] - params.keys():",
            "        raise ValueError(f\"missing required params: {', '.join(sorted(missing))}\")",
            "    if unknown := params.keys() - SERVER_NOTIFICATION_PARAM_ALLOWED[method]:",
            "        raise ValueError(f\"unknown params: {', '.join(sorted(unknown))}\")",
            "    for name, value in params.items():",
            "        types = SERVER_NOTIFICATION_PARAM_TYPES[method]",
            "        _validate_protocol_value(value, types[name if name in types else f'{name}?'], name)",
            "",
            "SERVER_REQUEST_PARAM_TYPES: dict[str, dict[str, str]] = {",
            *(f"    {method!r}: {definition.get('params', {})!r}," for method, definition in server_requests.items()),
            "}",
            f"SERVER_REQUEST_RESULT_TYPES: dict[str, str] = {server_request_result_types!r}",
            "",
            "def validate_server_request_params(method: str, params: object) -> None:",
            "    types = SERVER_REQUEST_PARAM_TYPES.get(method)",
            "    if types is None:",
            "        raise ValueError(f\"unknown server request: {method}\")",
            "    if not isinstance(params, dict):",
            "        raise ValueError(\"params must be an object\")",
            "    required = {name for name in types if not name.endswith('?')}",
            "    allowed = {name.removesuffix('?') for name in types}",
            "    if missing := required - params.keys():",
            "        raise ValueError(f\"missing required params: {', '.join(sorted(missing))}\")",
            "    if unknown := params.keys() - allowed:",
            "        raise ValueError(f\"unknown params: {', '.join(sorted(unknown))}\")",
            "    for name, value in params.items():",
            "        _validate_protocol_value(value, types[name if name in types else f'{name}?'], name)",
            "",
            "def validate_server_request_result(method: str, result: object) -> None:",
            "    if expected := SERVER_REQUEST_RESULT_TYPES.get(method):",
            "        if not _matches_protocol_type(result, expected):",
            "            raise ValueError(f\"result for '{method}' must be {expected}\")",
            "",
        ]
    )
    typescript.extend(
        [
            "export interface RpcSchema {",
            *(
                f'  {json.dumps(method)}: {{ params: {pascal(method)}Params; result: {pascal(method)}Response }};'
                for method in methods
            ),
            "}",
            "export type RpcParams<M extends RpcMethod> = RpcSchema[M][\"params\"];",
            "export type RpcResult<M extends RpcMethod> = RpcSchema[M][\"result\"];",
            "export type ClientRequest = {",
            "  [M in RpcMethod]: { method: M; id: RequestId; params: RpcParams<M> };",
            "}[RpcMethod];",
            "export type ClientNotification =",
            *(f"  | {{ method: {json.dumps(method)}; params: {pascal(method)}Params }}" for method in client_notifications),
            ";",
            "export type ServerNotification =",
            *(
                f"  | {{ method: {json.dumps(method)}; params: {pascal(method)}NotificationParams }}"
                for method in server_notifications
            ),
            ";",
            "export interface ServerRequestSchema {",
            *(
                f'  {json.dumps(method)}: {{ params: {pascal(method)}Params; result: {pascal(method)}Response }};'
                for method in server_requests
            ),
            "}",
            "export type ServerRequest = {",
            "  [M in ServerRequestMethod]: { id: RequestId; method: M; params: ServerRequestSchema[M][\"params\"] }",
            "}[ServerRequestMethod];",
            "export type RpcSuccess<M extends RpcMethod> = { id: RequestId; result: RpcResult<M> };",
            "export type RpcFailure = { id: RequestId; error: { code: number; message: string; data?: unknown } };",
            "export type ProtocolEvent = Event;",
            "",
        ]
    )
    definitions["ClientRequest"] = {"oneOf": [{"$ref": f"#/$defs/{name}"} for name in request_names]}
    definitions["ClientNotification"] = {
        "oneOf": [{"$ref": f"#/$defs/{name}"} for name in client_notification_names]
    }
    definitions["ServerNotification"] = {
        "oneOf": [{"$ref": f"#/$defs/{name}"} for name in server_notification_names]
    }
    definitions["ServerRequest"] = {
        "oneOf": [{"$ref": f"#/$defs/{name}"} for name in server_request_names]
    }
    definitions["EventType"] = {"type": "string", "enum": notifications}
    definitions["ItemType"] = {"type": "string", "enum": item_types}
    bundle = {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "$id": f"https://hekgemi.local/protocol/v{spec['version'].split('.')[0]}.schema.json",
        "title": f"HekGemi App Server Protocol {spec['version']}",
        "version": spec["version"],
        "$defs": definitions,
    }
    return "\n".join(python), "\n".join(typescript), bundle


def generated(root: Path) -> dict[Path, str]:
    spec = json.loads((root / "protocol/v2.json").read_text(encoding="utf-8"))
    python, typescript, schema = generated_types(spec)
    return {
        root / "src/minisweagent/runtime/protocol_v2.py": python,
        root / "frontend/src/protocol/v2.ts": typescript,
        root / "protocol/generated/v2.schema.json": json.dumps(schema, ensure_ascii=False, indent=2) + "\n",
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    stale = []
    for path, content in generated(root).items():
        if args.check:
            if not path.is_file() or path.read_text(encoding="utf-8") != content:
                stale.append(str(path.relative_to(root)))
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content, encoding="utf-8")
    if stale:
        raise SystemExit(f"Generated protocol types are stale: {', '.join(stale)}")


if __name__ == "__main__":
    main()
