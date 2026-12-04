from diff_parser import parse_added_lines


def test_added_line_numbers_with_context_and_deletion():
    patch = """@@ -10,3 +10,4 @@
 context
-old line
+new line
+another new line
 tail
"""
    result = parse_added_lines(patch)
    assert [(line.line_number, line.content) for line in result] == [
        (11, "new line"),
        (12, "another new line"),
    ]


def test_multiple_hunks():
    patch = """@@ -1,1 +1,2 @@
 first
+added one
@@ -20,1 +21,2 @@
 existing
+added two
"""
    result = parse_added_lines(patch)
    assert [line.line_number for line in result] == [2, 22]
