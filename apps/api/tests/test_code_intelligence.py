from code_intelligence.parser import detect_language, parse_source_file
from app.services.embeddings import embed_texts


def test_detect_supported_languages():
    assert detect_language("src/service.py") == "python"
    assert detect_language("web/app.ts") == "typescript"
    assert detect_language("src/Main.java") == "java"
    assert detect_language("README.md") is None


def test_python_ast_chunks_symbols_imports_and_cross_file_call_reference():
    source = '''from data_access import get_customer\n\nclass CustomerService:\n    def fetch_customer(self, customer_id):\n        return get_customer(customer_id)\n'''
    parsed = parse_source_file("services/customer_service.py", source)

    assert parsed.language == "python"
    assert any(symbol.name == "CustomerService" and symbol.symbol_type == "class" for symbol in parsed.symbols)
    assert any(symbol.name == "fetch_customer" and symbol.symbol_type == "function" for symbol in parsed.symbols)
    assert any(item.module == "data_access" and item.imported_name == "get_customer" for item in parsed.imports)
    assert any(
        reference.target_name == "get_customer"
        and reference.source_symbol_qualified_name == "CustomerService.fetch_customer"
        for reference in parsed.references
    )
    assert any(chunk.qualified_name == "CustomerService.fetch_customer" for chunk in parsed.chunks)


def test_javascript_ast_extracts_functions_and_calls():
    source = '''import { loadUser } from "./users";\nexport function profile(id) {\n  return loadUser(id);\n}\n'''
    parsed = parse_source_file("src/profile.js", source)
    assert parsed.language == "javascript"
    assert any(symbol.name == "profile" for symbol in parsed.symbols)
    assert any(item.module == "./users" for item in parsed.imports)
    assert any(item.target_name == "loadUser" for item in parsed.references)


def test_hash_embedding_is_deterministic_and_has_expected_dimensions():
    first, second = embed_texts(["find customer by id", "find customer by id"])
    assert len(first) == 1536
    assert first == second
    assert any(value != 0 for value in first)
