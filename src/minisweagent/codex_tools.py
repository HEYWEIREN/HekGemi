"""Small, provider-independent tool runtime used by CodexAgent."""

import base64
import io
import json
import os
import re
import shlex
import sys
from collections.abc import Callable
from contextlib import redirect_stderr, redirect_stdout
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

from minisweagent import Environment
from minisweagent.codex_types import ToolCall, ToolResult, ToolRisk
from minisweagent.control_plane import guard_shell_command
from minisweagent.shell_hang_guard import guard_windows_shell_hang


@dataclass(frozen=True)
class ToolContext:
    environment: Environment
    workspace_root: Path


class Tool(Protocol):
    name: str
    description: str
    parameters: dict[str, Any]
    risk: ToolRisk

    def execute(self, arguments: dict[str, Any], context: ToolContext) -> str | dict[str, Any]: ...

    def schema(self) -> dict[str, Any]: ...


@dataclass(frozen=True)
class FunctionTool:
    name: str
    description: str
    parameters: dict[str, Any]
    risk: ToolRisk
    handler: Callable[[dict[str, Any], ToolContext], str | dict[str, Any]]

    def execute(self, arguments: dict[str, Any], context: ToolContext) -> str | dict[str, Any]:
        return self.handler(arguments, context)

    def schema(self) -> dict[str, Any]:
        return {
            "type": "function",
            "name": self.name,
            "description": self.description,
            "parameters": self.parameters,
            "strict": set(self.parameters.get("required", [])) == set(self.parameters.get("properties", {})),
        }


class ToolRegistry:
    def __init__(
        self,
        tools: list[Tool],
        *,
        before_tool: Callable[[ToolCall, Tool], None] | None = None,
        after_tool: Callable[[ToolCall, ToolResult], None] | None = None,
    ):
        self._tools = {tool.name: tool for tool in tools}
        self.before_tool = before_tool
        self.after_tool = after_tool

    def schemas(self) -> list[dict[str, Any]]:
        return [tool.schema() for tool in self._tools.values()]

    def get(self, name: str) -> Tool | None:
        return self._tools.get(name)

    def execute(self, call: ToolCall, context: ToolContext) -> ToolResult:
        tool = self.get(call.name)
        if tool is None:
            return ToolResult(call.call_id, f"Unknown tool: {call.name}", True)
        try:
            _validate_arguments(call.arguments, tool.parameters)
            if self.before_tool:
                self.before_tool(call, tool)
            output = tool.execute(call.arguments, context)
            result = (
                ToolResult(
                    call.call_id,
                    str(output.get("output", "")),
                    bool(output.get("is_error", output.get("returncode", 0) != 0)),
                    output,
                )
                if isinstance(output, dict)
                else ToolResult(call.call_id, output)
            )
        except Exception as error:
            result = ToolResult(
                call.call_id, str(error) or type(error).__name__, True, {"error_type": type(error).__name__}
            )
        if self.after_tool:
            self.after_tool(call, result)
        return result


def object_schema(properties: dict[str, Any], required: list[str]) -> dict[str, Any]:
    return {"type": "object", "properties": properties, "required": required, "additionalProperties": False}


def _validate_arguments(arguments: dict[str, Any], schema: dict[str, Any]) -> None:
    if not isinstance(arguments, dict):
        raise ValueError("Tool arguments must be an object")
    required = schema.get("required", [])
    if missing := [name for name in required if name not in arguments]:
        raise ValueError(f"Missing required arguments: {', '.join(missing)}")
    properties = schema.get("properties", {})
    if schema.get("additionalProperties") is False and (extra := arguments.keys() - properties.keys()):
        raise ValueError(f"Unknown arguments: {', '.join(sorted(extra))}")
    python_types = {
        "string": str,
        "integer": int,
        "number": (int, float),
        "boolean": bool,
        "object": dict,
        "array": list,
    }
    for name, value in arguments.items():
        definition = properties.get(name, {})
        expected = definition.get("type")
        if expected in python_types and not isinstance(value, python_types[expected]):
            raise ValueError(f"Argument '{name}' must be {expected}")
        if expected in {"integer", "number"} and isinstance(value, bool):
            raise ValueError(f"Argument '{name}' must be {expected}")
        if "enum" in definition and value not in definition["enum"]:
            raise ValueError(f"Argument '{name}' must be one of {definition['enum']}")
        if "minimum" in definition and value < definition["minimum"]:
            raise ValueError(f"Argument '{name}' must be at least {definition['minimum']}")


def _shell(arguments: dict[str, Any], context: ToolContext) -> dict[str, Any]:
    command = str(arguments.get("command") or "")
    if blocked := guard_shell_command(command):
        return {"output": blocked, "is_error": True, "returncode": 1}
    if blocked := guard_windows_shell_hang(command):
        return {"output": blocked, "is_error": True, "returncode": 1}
    result = context.environment.execute({"command": command})
    return {"output": result.get("output", ""), "is_error": result.get("returncode", 0) != 0, **result}


def _shell_quote(value: str) -> str:
    """Quote a value for the environment shell (PowerShell on Windows sandbox, POSIX sh otherwise)."""
    if os.name == "nt":
        return "'" + value.replace("'", "''") + "'"
    return shlex.quote(value)


def _prefer_inprocess(context: ToolContext) -> bool:
    env = context.environment
    name = type(env).__name__
    if name == "LocalEnvironment":
        return True
    if name == "SandboxEnvironment":
        return getattr(env, "backend", "local") == "local"
    return False


def _execute_inprocess(source: str, arguments: dict[str, Any], context: ToolContext) -> dict[str, Any]:
    """Run workspace helper scripts in-process to avoid Windows python3 / quoting issues."""
    payload = base64.urlsafe_b64encode(json.dumps(arguments).encode()).decode()
    workspace = context.workspace_root.expanduser().resolve()
    stdout = io.StringIO()
    stderr = io.StringIO()
    old_argv = sys.argv
    old_cwd = Path.cwd()
    try:
        sys.argv = ["hekgemi-tool", payload]
        os.chdir(workspace)
        with redirect_stdout(stdout), redirect_stderr(stderr):
            exec(compile(source, "<hekgemi-tool>", "exec"), {})
        output = stdout.getvalue()
        err = stderr.getvalue()
        if err:
            output = f"{output}{err}" if output else err
        return {"output": output, "is_error": False, "returncode": 0}
    except Exception as error:
        mixed = stdout.getvalue() + stderr.getvalue()
        message = f"{type(error).__name__}: {error}"
        output = f"{mixed}\n{message}".strip() if mixed else message
        return {"output": output, "is_error": True, "returncode": 1}
    finally:
        sys.argv = old_argv
        os.chdir(old_cwd)


def _environment_python(source: str, arguments: dict[str, Any], context: ToolContext) -> dict[str, Any]:
    if _prefer_inprocess(context):
        return _execute_inprocess(source, arguments, context)
    payload = base64.urlsafe_b64encode(json.dumps(arguments).encode()).decode()
    command = f"{_shell_quote(sys.executable)} -c {_shell_quote(source)} {_shell_quote(payload)}"
    return context.environment.execute({"command": command})


_PATH_SETUP = """import base64,json,sys
from pathlib import Path
a=json.loads(base64.urlsafe_b64decode(sys.argv[1]))
root=Path.cwd().resolve()
p=(root/a.get('path','.')).resolve()
if not p.is_relative_to(root): raise ValueError('Path is outside workspace')
"""


def _read_file(arguments: dict[str, Any], context: ToolContext) -> dict[str, Any]:
    return _environment_python(
        _PATH_SETUP
        + """lines=p.read_text(encoding='utf-8',errors='replace').splitlines()
start=max(int(a.get('start_line',1)),1)-1
end=min(start+int(a.get('line_count',400)),len(lines))
print('\\n'.join(f'{i+1}: {lines[i]}' for i in range(start,end)))
""",
        arguments,
        context,
    )


def _list_files(arguments: dict[str, Any], context: ToolContext) -> dict[str, Any]:
    return _environment_python(
        _PATH_SETUP
        + """depth=max(int(a.get('depth',2)),0)
files=[]
for child in sorted(p.rglob('*')):
    if len(child.relative_to(p).parts)<=depth:
        files.append(f"{child.relative_to(root)}{'/' if child.is_dir() else ''}")
print('\\n'.join(files[:2000]))
""",
        arguments,
        context,
    )


def _search_files(arguments: dict[str, Any], context: ToolContext) -> dict[str, Any]:
    return _environment_python(
        _PATH_SETUP
        + """import re
pattern=re.compile(a['pattern'])
matches=[]
for file in p.rglob(a.get('glob','*')):
    if not file.is_file(): continue
    for number,line in enumerate(file.read_text(encoding='utf-8',errors='replace').splitlines(),1):
        if pattern.search(line):
            matches.append(f'{file.relative_to(root)}:{number}:{line}')
            if len(matches)>=1000: break
    if len(matches)>=1000: break
print('\\n'.join(matches))
""",
        arguments,
        context,
    )


def _apply_patch(arguments: dict[str, Any], context: ToolContext) -> dict[str, Any]:
    return _environment_python(
        _PATH_SETUP
        + """patch=a['patch'].strip().splitlines()
if not patch or patch[0].strip()!='*** Begin Patch': raise ValueError("The first line of the patch must be '*** Begin Patch'")
if patch[-1].strip()!='*** End Patch': raise ValueError("The last line of the patch must be '*** End Patch'")

def path(value):
    result=(root/value).resolve()
    if not result.is_relative_to(root): raise ValueError('Patch path is outside workspace')
    return result

def marker(line):
    value=line.strip()
    return any(value.startswith(prefix) for prefix in ('*** Add File: ','*** Delete File: ','*** Update File: ')) or value=='*** End Patch'

def find(lines, sequence, start, eof=False):
    if not sequence: return len(lines) if eof else start
    candidates=range(start,len(lines)-len(sequence)+1)
    for normalize in (lambda value:value,lambda value:value.rstrip(),lambda value:value.strip()):
        wanted=[normalize(value) for value in sequence]
        for index in candidates:
            if [normalize(value) for value in lines[index:index+len(sequence)]]==wanted:
                if not eof or index+len(sequence)==len(lines): return index
    raise ValueError('Failed to find expected patch context')

def update_file(source, chunks):
    lines=source.read_text(encoding='utf-8').splitlines()
    cursor=0
    for context,old,new,eof in chunks:
        if context:
            cursor=find(lines,[context],cursor)+1
        index=find(lines,old,cursor,eof)
        lines[index:index+len(old)]=new
        cursor=index+len(new)
    return '\\n'.join(lines)+'\\n'

changes=[]
i=1
while i<len(patch)-1:
    header=patch[i].strip()
    if not header:
        i+=1
        continue
    if header.startswith('*** Add File: '):
        relative=header.removeprefix('*** Add File: ')
        i+=1
        content=[]
        while i<len(patch) and not marker(patch[i]):
            if not patch[i].startswith('+'): raise ValueError(f"Invalid Add File line: {patch[i]}")
            content.append(patch[i][1:])
            i+=1
        target=path(relative)
        target.parent.mkdir(parents=True,exist_ok=True)
        target.write_text('\\n'.join(content)+'\\n',encoding='utf-8')
        changes.append(('A',relative))
        continue
    if header.startswith('*** Delete File: '):
        relative=header.removeprefix('*** Delete File: ')
        target=path(relative)
        if not target.is_file(): raise ValueError(f'Failed to read {relative}')
        target.unlink()
        changes.append(('D',relative))
        i+=1
        continue
    if header.startswith('*** Update File: '):
        relative=header.removeprefix('*** Update File: ')
        source=path(relative)
        if not source.is_file(): raise ValueError(f'Failed to read {relative}')
        i+=1
        move=''
        if i<len(patch) and patch[i].strip().startswith('*** Move to: '):
            move=patch[i].strip().removeprefix('*** Move to: ')
            i+=1
        chunks=[]
        context=None
        old=[]
        new=[]
        eof=False
        while i<len(patch) and not marker(patch[i]):
            line=patch[i]
            stripped=line.strip()
            if stripped=='@@' or stripped.startswith('@@ '):
                if old or new: chunks.append((context,old,new,eof))
                context=stripped[3:] if stripped.startswith('@@ ') else None
                old=[]
                new=[]
                eof=False
            elif stripped=='*** End of File':
                eof=True
            elif line.startswith(' '):
                old.append(line[1:])
                new.append(line[1:])
            elif line.startswith('-'):
                old.append(line[1:])
            elif line.startswith('+'):
                new.append(line[1:])
            else:
                raise ValueError(f'Invalid Update File line: {line}')
            i+=1
        if old or new: chunks.append((context,old,new,eof))
        if not chunks: raise ValueError(f"Update file hunk for path '{relative}' is empty")
        content=update_file(source,chunks)
        target=path(move) if move else source
        target.parent.mkdir(parents=True,exist_ok=True)
        target.write_text(content,encoding='utf-8')
        if move:
            source.unlink()
        changes.append(('M',move or relative))
        continue
    raise ValueError(f'Invalid patch hunk: {patch[i]}')
print('Success. Updated the following files:')
print('\\n'.join(f'{status} {name}' for status,name in changes))
""",
        arguments,
        context,
    )


def _view_image(arguments: dict[str, Any], context: ToolContext) -> dict[str, Any]:
    return _environment_python(
        _PATH_SETUP
        + """import base64,mimetypes
if not p.is_file(): raise ValueError('Image does not exist')
mime=mimetypes.guess_type(p.name)[0] or 'application/octet-stream'
print(json.dumps({'path':str(p.relative_to(root)),'mimeType':mime,'data':base64.b64encode(p.read_bytes()).decode()}))
""",
        arguments,
        context,
    )


def builtin_tools() -> list[Tool]:
    string = {"type": "string"}
    return [
        FunctionTool(
            "shell",
            "Execute a shell command in the selected environment.",
            object_schema({"command": string}, ["command"]),
            "execute",
            _shell,
        ),
        FunctionTool(
            "read_file",
            "Read UTF-8 text from a workspace file with line numbers.",
            object_schema(
                {
                    "path": string,
                    "start_line": {"type": "integer", "minimum": 1},
                    "line_count": {"type": "integer", "minimum": 1},
                },
                ["path"],
            ),
            "read",
            _read_file,
        ),
        FunctionTool(
            "list_files",
            "List files below a workspace path.",
            object_schema({"path": string, "depth": {"type": "integer", "minimum": 0}}, []),
            "read",
            _list_files,
        ),
        FunctionTool(
            "search_files",
            "Search UTF-8 workspace files using a regular expression.",
            object_schema({"pattern": string, "path": string, "glob": string}, ["pattern"]),
            "read",
            _search_files,
        ),
        FunctionTool(
            "apply_patch",
            "Apply a Codex patch delimited by *** Begin Patch and *** End Patch inside the workspace.",
            object_schema({"patch": string}, ["patch"]),
            "write",
            _apply_patch,
        ),
        FunctionTool(
            "view_image",
            "Load an image attachment from the workspace for multimodal inspection.",
            object_schema({"path": string}, ["path"]),
            "read",
            _view_image,
        ),
    ]
