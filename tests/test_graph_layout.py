from graph import layer_nodes, render_graph_html


def test_layer_levels_by_prerequisite_depth():
    # b и c требуют a => a на уровне 0, b/c на уровне 1
    prereq = [("b", "a"), ("c", "a")]
    levels = layer_nodes(["a", "b", "c"], prereq)
    assert levels["a"] == 0
    assert levels["b"] == 1 and levels["c"] == 1


def test_render_html_is_selfcontained_and_labels_nodes():
    nodes = [{"slug": "a", "technique": "Техника А", "level": 0},
             {"slug": "b", "technique": "Техника Б", "level": 1}]
    edges = [("b", "a", "prerequisite")]
    html = render_graph_html(nodes, edges)
    assert html.lstrip().startswith("<!DOCTYPE html>")
    assert "Техника А" in html and "Техника Б" in html
    assert "<svg" in html
    assert "http://" not in html.replace("http://www.w3.org", "")  # без внешних ресурсов, кроме SVG-namespace
