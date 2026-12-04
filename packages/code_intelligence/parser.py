"""Tree-sitter based source parsing, AST chunking, symbol/import/call extraction."""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import PurePosixPath
import re
from typing import Iterable

from tree_sitter_language_pack import get_parser, detect_language_from_path


# Keep this allow-list explicit: the indexer should not try to parse generated,
# binary, dependency-lock, or arbitrary data files as source code.
EXTENSION_LANGUAGE = {
    ".py": "python", ".pyi": "python",
    ".js": "javascript", ".jsx": "javascript", ".mjs": "javascript", ".cjs": "javascript",
    ".ts": "typescript", ".tsx": "tsx",
    ".java": "java", ".go": "go", ".rs": "rust",
    ".c": "c", ".h": "c", ".cc": "cpp", ".cpp": "cpp", ".cxx": "cpp",
    ".hpp": "cpp", ".hh": "cpp", ".rb": "ruby", ".php": "php",
    ".cs": "c_sharp", ".swift": "swift", ".kt": "kotlin", ".kts": "kotlin",
    ".sh": "bash", ".bash": "bash",
}

SYMBOL_NODE_TYPES: dict[str, dict[str, str]] = {
    "python": {"function_definition": "function", "class_definition": "class"},
    "javascript": {
        "function_declaration": "function", "generator_function_declaration": "function",
        "class_declaration": "class", "method_definition": "method",
    },
    "typescript": {
        "function_declaration": "function", "class_declaration": "class",
        "method_definition": "method", "interface_declaration": "interface",
        "type_alias_declaration": "type",
        "abstract_class_declaration": "class",
    },
    "tsx": {
        "function_declaration": "function", "class_declaration": "class",
        "method_definition": "method", "interface_declaration": "interface",
        "type_alias_declaration": "type",
    },
    "java": {
        "class_declaration": "class", "interface_declaration": "interface",
        "enum_declaration": "enum", "method_declaration": "method",
        "constructor_declaration": "constructor", "record_declaration": "class",
    },
    "go": {"function_declaration": "function", "method_declaration": "method", "type_spec": "type"},
    "rust": {
        "function_item": "function", "struct_item": "struct", "enum_item": "enum",
        "trait_item": "trait", "impl_item": "impl", "type_item": "type",
    },
    "c": {"function_definition": "function", "struct_specifier": "struct", "enum_specifier": "enum"},
    "cpp": {
        "function_definition": "function", "class_specifier": "class",
        "struct_specifier": "struct", "enum_specifier": "enum",
        "namespace_definition": "namespace",
    },
    "ruby": {"method": "method", "singleton_method": "method", "class": "class", "module": "module"},
    "php": {
        "function_definition": "function", "method_declaration": "method",
        "class_declaration": "class", "interface_declaration": "interface",
        "trait_declaration": "trait",
    },
    "c_sharp": {
        "class_declaration": "class", "interface_declaration": "interface",
        "struct_declaration": "struct", "method_declaration": "method",
        "constructor_declaration": "constructor", "enum_declaration": "enum",
    },
    "swift": {
        "function_declaration": "function", "class_declaration": "class",
        "struct_declaration": "struct", "protocol_declaration": "interface",
        "enum_declaration": "enum",
    },
    "kotlin": {
        "function_declaration": "function", "class_declaration": "class",
        "object_declaration": "class", "property_declaration": "property",
    },
    "bash": {"function_definition": "function"},
}

IMPORT_NODE_TYPES: dict[str, set[str]] = {
    "python": {"import_statement", "import_from_statement"},
    "javascript": {"import_statement"}, "typescript": {"import_statement"}, "tsx": {"import_statement"},
    "java": {"import_declaration"}, "go": {"import_declaration"}, "rust": {"use_declaration"},
    "c": {"preproc_include"}, "cpp": {"preproc_include"},
    "ruby": {"call"}, "php": {"namespace_use_declaration", "namespace_name"},
    "c_sharp": {"using_directive"}, "swift": {"import_declaration"},
    "kotlin": {"import"}, "bash": {"command"},
}

CALL_NODE_TYPES: dict[str, set[str]] = {
    "python": {"call"},
    "javascript": {"call_expression", "new_expression"},
    "typescript": {"call_expression", "new_expression"},
    "tsx": {"call_expression", "new_expression"},
    "java": {"method_invocation", "object_creation_expression"},
    "go": {"call_expression"}, "rust": {"call_expression", "call_expression"},
    "c": {"call_expression"}, "cpp": {"call_expression"},
    "ruby": {"call"}, "php": {"function_call_expression", "member_call_expression", "scoped_call_expression"},
    "c_sharp": {"invocation_expression", "object_creation_expression"},
    "swift": {"call_expression"}, "kotlin": {"call_expression"}, "bash": {"command"},
}

IDENTIFIER_TYPES = {
    "identifier", "type_identifier", "property_identifier", "field_identifier",
    "simple_identifier", "constant", "namespace_identifier", "name",
}


@dataclass(frozen=True)
class ParsedChunk:
    chunk_type: str
    name: str | None
    qualified_name: str | None
    start_line: int
    end_line: int
    content: str


@dataclass(frozen=True)
class ParsedSymbol:
    name: str
    qualified_name: str
    symbol_type: str
    signature: str
    start_line: int
    end_line: int
    chunk_index: int


@dataclass(frozen=True)
class ParsedImport:
    module: str
    imported_name: str | None
    alias: str | None
    line: int


@dataclass(frozen=True)
class ParsedReference:
    target_name: str
    reference_type: str
    line: int
    source_symbol_qualified_name: str | None


@dataclass
class ParsedFile:
    language: str
    chunks: list[ParsedChunk] = field(default_factory=list)
    symbols: list[ParsedSymbol] = field(default_factory=list)
    imports: list[ParsedImport] = field(default_factory=list)
    references: list[ParsedReference] = field(default_factory=list)
    has_syntax_errors: bool = False


def detect_language(path: str) -> str | None:
    """Return an explicitly supported language for a repository path."""
    suffix = PurePosixPath(path).suffix.lower()
    if suffix in EXTENSION_LANGUAGE:
        return EXTENSION_LANGUAGE[suffix]
    detected = detect_language_from_path(path)
    if detected and detected in SYMBOL_NODE_TYPES:
        return detected
    return None


def _node_text(node) -> str:
    raw = node.text or b""
    if isinstance(raw, str):
        return raw
    return raw.decode("utf-8", errors="replace")


def _node_name(node) -> str | None:
    name_node = node.child_by_field_name("name")
    if name_node is not None:
        value = _node_text(name_node).strip()
        if value:
            return value.lstrip("$")
    for child in node.children:
        if child.type in IDENTIFIER_TYPES:
            value = _node_text(child).strip()
            if value:
                return value.lstrip("$")
    return None


def _split_content(content: str, start_line: int, max_chars: int) -> list[tuple[int, int, str]]:
    lines = content.splitlines()
    if not lines:
        return [(start_line, start_line, content)]
    pieces: list[tuple[int, int, str]] = []
    current: list[str] = []
    current_len = 0
    piece_start = start_line
    for offset, line in enumerate(lines):
        if current and current_len + len(line) + 1 > max_chars:
            pieces.append((piece_start, start_line + offset - 1, "\n".join(current)))
            current = []
            current_len = 0
            piece_start = start_line + offset
        current.append(line)
        current_len += len(line) + 1
    if current:
        pieces.append((piece_start, start_line + len(lines) - 1, "\n".join(current)))
    return pieces


def _extract_imports(language: str, node_text: str, line: int) -> list[ParsedImport]:
    text = node_text.strip()
    output: list[ParsedImport] = []
    if language == "python":
        from_match = re.match(r"from\s+([\w.]+)\s+import\s+(.+)", text, re.S)
        if from_match:
            module, names = from_match.groups()
            for part in names.strip("() ").split(","):
                match = re.match(r"\s*([\w*]+)(?:\s+as\s+(\w+))?", part)
                if match:
                    output.append(ParsedImport(module, match.group(1), match.group(2), line))
            return output
        import_match = re.match(r"import\s+(.+)", text, re.S)
        if import_match:
            for part in import_match.group(1).split(","):
                match = re.match(r"\s*([\w.]+)(?:\s+as\s+(\w+))?", part)
                if match:
                    output.append(ParsedImport(match.group(1), None, match.group(2), line))
            return output
    if language in {"javascript", "typescript", "tsx"}:
        match = re.search(r"from\s*['\"]([^'\"]+)['\"]|import\s*\(['\"]([^'\"]+)['\"]\)", text)
        if match:
            output.append(ParsedImport(match.group(1) or match.group(2), None, None, line))
            return output
    if language == "java":
        match = re.search(r"import\s+(?:static\s+)?([\w.*]+)", text)
        if match:
            output.append(ParsedImport(match.group(1), None, None, line))
            return output
    if language == "go":
        for item in re.findall(r'(?:(\w+)\s+)?"([^"\n]+)"', text):
            output.append(ParsedImport(item[1], None, item[0] or None, line))
        return output
    if language == "rust":
        match = re.search(r"use\s+([^;]+)", text)
        if match:
            path = match.group(1).strip()
            output.append(ParsedImport(path, path.rsplit("::", 1)[-1], None, line))
            return output
    if language in {"c", "cpp"}:
        match = re.search(r"#\s*include\s*[<\"]([^>\"]+)[>\"]", text)
        if match:
            output.append(ParsedImport(match.group(1), None, None, line))
            return output
    if language == "ruby":
        match = re.search(r"(?:require|require_relative|load)\s*\(?\s*['\"]([^'\"]+)", text)
        if match:
            output.append(ParsedImport(match.group(1), None, None, line))
            return output
    if language == "php":
        match = re.search(r"use\s+([\\\w]+)", text)
        if match:
            output.append(ParsedImport(match.group(1), match.group(1).rsplit("\\", 1)[-1], None, line))
            return output
    if language == "c_sharp":
        match = re.search(r"using\s+([\w.]+)", text)
        if match:
            output.append(ParsedImport(match.group(1), None, None, line))
            return output
    if language == "swift":
        match = re.search(r"import\s+([\w.]+)", text)
        if match:
            output.append(ParsedImport(match.group(1), None, None, line))
            return output
    if language == "kotlin":
        match = re.search(r"import\s+([\w.*]+)", text)
        if match:
            output.append(ParsedImport(match.group(1), None, None, line))
            return output
    return output


def _call_target(language: str, node) -> str | None:
    candidate = node.child_by_field_name("function")
    if candidate is None and language == "java":
        candidate = node.child_by_field_name("name")
    if candidate is None:
        for child in node.children:
            if child.type in IDENTIFIER_TYPES or child.type in {
                "attribute", "member_expression", "field_expression", "selector_expression",
                "scoped_identifier", "generic_function", "qualified_name",
            }:
                candidate = child
                break
    if candidate is None:
        return None
    raw = _node_text(candidate).strip()
    if not raw:
        return None
    # For `obj.method(...)`, the symbol we can safely resolve is `method`.
    raw = raw.split("<", 1)[0].strip()
    parts = re.split(r"::|\.|->|#", raw)
    target = parts[-1].strip().lstrip("$")
    if not re.fullmatch(r"[A-Za-z_$][\w$]*", target):
        return None
    if target in {"if", "for", "while", "switch", "catch", "return", "new"}:
        return None
    return target


def parse_source_file(path: str, source: str, max_chunk_chars: int = 12000) -> ParsedFile:
    """Parse one source file and extract chunks, symbols, imports and call references.

    The extraction rules are intentionally conservative and language-specific.
    Tree-sitter provides syntax structure; symbol resolution across files happens
    after all changed files for a repository have been indexed.
    """
    language = detect_language(path)
    if not language:
        raise ValueError(f"Unsupported source file extension: {path}")
    parser = get_parser(language)
    tree = parser.parse(source.encode("utf-8"))
    if tree is None:
        raise RuntimeError(f"Tree-sitter returned no syntax tree for {path}")

    result = ParsedFile(language=language, has_syntax_errors=bool(tree.root_node.has_error))
    symbol_node_map = SYMBOL_NODE_TYPES.get(language, {})
    import_node_types = IMPORT_NODE_TYPES.get(language, set())
    call_node_types = CALL_NODE_TYPES.get(language, set())
    symbol_stack: list[tuple[str, str]] = []

    def visit(node) -> None:
        is_symbol = node.type in symbol_node_map
        current_qualified: str | None = None
        if is_symbol:
            name = _node_name(node)
            if name:
                parent_qualified = symbol_stack[-1][1] if symbol_stack else ""
                current_qualified = f"{parent_qualified}.{name}" if parent_qualified else name
                body = _node_text(node)
                start_line = node.start_point[0] + 1
                end_line = max(start_line, node.end_point[0] + (1 if node.end_point[1] else 0))
                # Include a source-line suffix only for overloads/duplicate names
                # inside the same lexical scope so database identity stays unique.
                if any(item.qualified_name == current_qualified for item in result.symbols):
                    current_qualified = f"{current_qualified}@{start_line}"
                first_chunk_index = len(result.chunks)
                kind = symbol_node_map[node.type]
                signature = body.splitlines()[0].strip() if body.splitlines() else name
                for part_start, part_end, part_text in _split_content(body, start_line, max_chunk_chars):
                    result.chunks.append(ParsedChunk(
                        chunk_type=kind, name=name, qualified_name=current_qualified,
                        start_line=part_start, end_line=part_end, content=part_text,
                    ))
                result.symbols.append(ParsedSymbol(
                    name=name, qualified_name=current_qualified, symbol_type=kind,
                    signature=signature[:1000], start_line=start_line,
                    end_line=end_line, chunk_index=first_chunk_index,
                ))
                symbol_stack.append((name, current_qualified))

        if node.type in import_node_types:
            result.imports.extend(_extract_imports(language, _node_text(node), node.start_point[0] + 1))

        if node.type in call_node_types:
            target = _call_target(language, node)
            if target:
                result.references.append(ParsedReference(
                    target_name=target, reference_type="call",
                    line=node.start_point[0] + 1,
                    source_symbol_qualified_name=(symbol_stack[-1][1] if symbol_stack else None),
                ))

        for child in node.children:
            visit(child)

        if is_symbol and current_qualified is not None:
            symbol_stack.pop()

    visit(tree.root_node)

    if not result.chunks and source.strip():
        lines = source.splitlines()
        for part_start, part_end, part_text in _split_content(source, 1, max_chunk_chars):
            result.chunks.append(ParsedChunk(
                chunk_type="module", name=None, qualified_name=None,
                start_line=part_start, end_line=part_end, content=part_text,
            ))
    return result
