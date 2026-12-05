import os
import pytest

EXAMPLE_PROJECT = os.path.normpath(
    os.path.join(
        os.path.dirname(__file__),
        "data/example_project",
    )
)


@pytest.fixture(scope="module")
def task_metadata():
    from openproblems.project.docs import read_task_metadata

    return read_task_metadata(EXAMPLE_PROJECT)


def test_read_task_metadata_keys(task_metadata):
    for key in (
        "proj_path",
        "proj_conf",
        "files",
        "comps",
        "task_graph",
        "task_graph_order",
    ):
        assert key in task_metadata


def test_read_task_metadata_graph_nodes(task_metadata):
    G = task_metadata["task_graph"]
    assert "comp_method" in G.nodes
    assert "comp_metric" in G.nodes
    assert "file_train" in G.nodes
    assert "file_prediction" in G.nodes


def test_read_task_metadata_graph_edges(task_metadata):
    G = task_metadata["task_graph"]
    # file -> comp (input)
    assert G.has_edge("file_train", "comp_method")
    # comp -> file (output)
    assert G.has_edge("comp_method", "file_prediction")


def test_render_task_readme_qmd_structure(task_metadata):
    from openproblems.project import render_task_readme_qmd

    result = render_task_readme_qmd(task_metadata)

    assert result.startswith("---\ntitle: Template\n")
    assert "\nformat: gfm\n" in result
    assert "## Description" in result
    assert "## Authors & contributors" in result
    assert "## API" in result
    assert "```mermaid" in result
    assert "flowchart TB" in result
    assert "```" in result


def test_render_task_readme_qmd_components(task_metadata):
    from openproblems.project import render_task_readme_qmd

    result = render_task_readme_qmd(task_metadata)

    assert "## Component type: Method" in result
    assert "## Component type: Metric" in result


def test_render_task_readme_qmd_file_formats(task_metadata):
    from openproblems.project import render_task_readme_qmd

    result = render_task_readme_qmd(task_metadata)

    assert "## File format: Training data" in result
    assert "## File format: Predicted data" in result


def test_render_task_readme_qmd_instructions(task_metadata):
    from openproblems.project import render_task_readme_qmd

    without = render_task_readme_qmd(task_metadata, add_instructions=False)
    with_inst = render_task_readme_qmd(task_metadata, add_instructions=True)

    assert "### Installation" not in without
    assert "### Installation" in with_inst


def test_render_task_readme_qmd_from_path():
    from openproblems.project import render_task_readme_qmd

    result = render_task_readme_qmd(EXAMPLE_PROJECT)
    assert "## API" in result


def test_task_graph_order_is_topological(task_metadata):
    G = task_metadata["task_graph"]
    order = task_metadata["task_graph_order"]

    assert sorted(order) == sorted(G.nodes)
    for node in order:
        for pred in G.predecessors(node):
            msg = f"{node} is rendered before its input {pred}"
            assert order.index(pred) < order.index(node), msg


def test_task_graph_order_keeps_multiple_roots_up_front():
    import networkx as nx
    from openproblems.project.docs.read_task_metadata import (
        _get_roots,
        _topological_order,
    )

    # a multimodal task: two raw datasets feeding a single processor
    G = nx.DiGraph()
    G.add_edges_from(
        [
            ("file_mod1", "comp_process"),
            ("file_mod2", "comp_process"),
            ("comp_process", "file_train"),
        ]
    )

    roots = _get_roots(G)
    order = _topological_order(G, roots)

    assert roots == ["file_mod1", "file_mod2"]
    assert order == ["file_mod1", "file_mod2", "comp_process", "file_train"]


def test_task_graph_order_includes_cyclic_nodes():
    import networkx as nx
    from openproblems.project.docs.read_task_metadata import (
        _get_roots,
        _topological_order,
    )

    G = nx.DiGraph()
    G.add_edges_from([("a", "b"), ("b", "c"), ("c", "b")])

    order = _topological_order(G, _get_roots(G))

    assert sorted(order) == ["a", "b", "c"]
    assert order[0] == "a"


def test_render_component_spec_non_file_arguments(task_metadata):
    from openproblems.project.docs import render_component_spec

    result = render_component_spec(task_metadata["comps"]["comp_data_processor"])

    # non-file arguments are part of the API too, and describe themselves
    # through `description` rather than the `summary` a __merge__ pulls in
    assert "`--seed`" in result
    assert "The seed for determining the train/test split" in result
    assert "Default: `1`" in result


def test_render_task_graph_edge_types():
    import networkx as nx

    from openproblems.project.docs.render_task_readme_qmd import _render_task_graph

    G = nx.DiGraph()
    G.add_node("file_a", label="A")
    G.add_node("comp_x", label="X", is_comp=True)
    G.add_node("file_b", label="B")
    G.add_node("file_c", label="C")
    G.add_edge("file_a", "comp_x", from_to="file_to_comp", required=True)
    G.add_edge("file_c", "comp_x", from_to="file_to_comp", required=False)
    G.add_edge("comp_x", "file_b", from_to="comp_to_file", required=True)
    G.add_edge("comp_x", "file_c", from_to="comp_to_file", required=False)

    result = _render_task_graph(
        {
            "task_graph": G,
            "task_graph_order": ["file_a", "comp_x", "file_b", "file_c"],
            "proj_conf": {},
        }
    )

    assert "  file_a---comp_x" in result
    assert "  file_c-.-comp_x" in result
    assert "  comp_x-->file_b" in result
    assert "  comp_x-.->file_c" in result


def _with_readme(task_metadata, readme):
    proj_conf = dict(task_metadata["proj_conf"])
    proj_conf["info"] = {**(proj_conf.get("info") or {}), "readme": readme}
    return {**task_metadata, "proj_conf": proj_conf}


def test_render_task_readme_qmd_readme_slots(task_metadata):
    from openproblems.project import render_task_readme_qmd

    result = render_task_readme_qmd(
        _with_readme(
            task_metadata,
            {
                "before_description": "SLOT_BEFORE_DESCRIPTION",
                "after_description": "SLOT_AFTER_DESCRIPTION",
                "before_api": "SLOT_BEFORE_API",
                "after_api": "SLOT_AFTER_API",
            },
        )
    )

    positions = [
        result.index(marker)
        for marker in [
            "SLOT_BEFORE_DESCRIPTION",
            "## Description",
            "SLOT_AFTER_DESCRIPTION",
            "## Authors & contributors",
            "SLOT_BEFORE_API",
            "## API",
            "## File format: Training data",
            "SLOT_AFTER_API",
        ]
    ]
    assert positions == sorted(positions)


def test_render_task_readme_qmd_readme_string_goes_before_api(task_metadata):
    from openproblems.project import render_task_readme_qmd

    result = render_task_readme_qmd(_with_readme(task_metadata, "## Installation\n"))

    assert "## Installation\n\n## API" in result


def test_render_task_readme_qmd_readme_without_slots(task_metadata):
    from openproblems.project import render_task_readme_qmd

    assert render_task_readme_qmd(_with_readme(task_metadata, None)) == (
        render_task_readme_qmd(task_metadata)
    )


def test_render_task_readme_qmd_readme_unknown_slot(task_metadata):
    from openproblems.project import render_task_readme_qmd

    with pytest.raises(ValueError, match="before_descripton"):
        render_task_readme_qmd(
            _with_readme(task_metadata, {"before_descripton": "typo"})
        )


def test_render_task_readme_qmd_readme_slot_cites_doi(task_metadata):
    from openproblems.project import render_task_readme_qmd
    from openproblems.project.docs._citations import cite

    doi = "10.1371/journal.pcbi.1006245"
    result = render_task_readme_qmd(
        _with_readme(task_metadata, {"after_api": f"Please cite [{doi}]."})
    )

    assert f"Please cite {cite([doi])}." in result
    assert "references:" in result.split("---")[1]
