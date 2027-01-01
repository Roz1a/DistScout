"""Static JavaScript references. Never import or execute the scanned code."""
import re
from tree_sitter import Language, Parser
import tree_sitter_javascript

LANGUAGE = Language(tree_sitter_javascript.language())


def walk(node):
    # Iterative traversal also works for deeply nested generated code.
    cursor = node.walk()
    while True:
        yield cursor.node
        if cursor.goto_first_child():
            continue
        while not cursor.goto_next_sibling():
            if not cursor.goto_parent():
                return


def literal(node):
    if node is None or node.type not in ("string", "template_string"):
        return None
    if any(n.type == "template_substitution" for n in node.named_children):
        return None
    value = node.text.decode()[1:-1]
    if re.search(r"\\[^/'`\"]", value):
        return None
    return re.sub(r"\\(.)", r"\1", value)


def javascript(source, issue, first=1, document=None):
    """Yield (line, reference, resolution mode). document is a known HTML base."""
    tree = Parser(LANGUAGE).parse(source.encode())
    if tree.root_node.has_error:
        bad = next((n for n in walk(tree.root_node) if n.is_error or n.is_missing), tree.root_node)
        issue("JS_SYNTAX", "Check JavaScript syntax near column " + str(bad.start_point.column + 1),
              first + bad.start_point.row)
    for n in walk(tree.root_node):
        mode = "module"
        if n.type in ("import_statement", "export_statement"):
            target = n.child_by_field_name("source")
            if target is None:
                continue
        elif n.type in ("call_expression", "new_expression"):
            func = n.child_by_field_name("function") or n.child_by_field_name("constructor")
            args = n.child_by_field_name("arguments")
            if not func or not args or func.end_byte - func.start_byte > 24:
                continue
            name = func.text.decode()
            values = [a for a in args.named_children if a.type != "comment"]
            if not values:
                continue
            target = values[0]
            if name in ("require", "require.resolve"):
                mode = "commonjs"
            elif name == "URL" and len(values) == 2 and values[1].text == b"import.meta.url":
                mode = "asset"
            elif name in ("fetch", "Worker", "SharedWorker", "Audio"):
                if target.type == "new_expression":
                    continue
                mode = "document"
            elif name != "import":
                continue
        else:
            continue
        line = first + target.start_point.row
        path = literal(target)
        if path is None:
            issue("JS_DYNAMIC", "Computed or escaped path. Check with --require", line, True)
            continue
        if mode in ("module", "commonjs") and not path.startswith(("/", "./", "../")) and ":" not in path:
            issue("JS_PACKAGE", "Package or alias skipped: " + path, line, True)
            continue
        if mode == "document" and not path.startswith("/") and ":" not in path:
            if document is None:
                issue("JS_BASE", "Document URL unknown. Check manually: " + path, line, True)
                continue
            path = "/" + document.rstrip("/") + ("/" if document else "") + path
        yield line, path, mode
